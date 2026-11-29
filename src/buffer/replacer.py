"""
Políticas de Substituição de Páginas (Replacers).
Conforme especificado em PLANO_IMPLEMENTACAO.md (Módulos 2.3, 2.4 e 2.7) e §3.2 da Avaliação 2.
Políticas suportadas: LRU (Least Recently Used), MRU (Most Recently Used),
FIFO (First-In, First-Out) e Clock (Segunda Chance),
com suporte a Toss-Immediate e Retenção Preferencial por Prioridade.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Set
from src.buffer.constants import PRIORITY_NORMAL


class Replacer(ABC):
    """
    Interface abstrata para algoritmos de substituição de páginas do buffer pool.
    """
    @abstractmethod
    def pin(self, frame_id: int) -> None:
        """Remove o frame dos candidatos a expulsão (em uso)."""
        pass

    @abstractmethod
    def unpin(
        self,
        frame_id: int,
        toss_immediate: bool = False,
        priority: int = PRIORITY_NORMAL,
    ) -> None:
        """Torna o frame elegível para expulsão quando seu pin_count atinge 0."""
        pass

    @abstractmethod
    def victim(self) -> Optional[int]:
        """Seleciona e remove um frame vítima para expulsão. Retorna None se todos estiverem fixados."""
        pass

    @abstractmethod
    def size(self) -> int:
        """Quantidade de frames atualmente elegíveis para expulsão."""
        pass

    @abstractmethod
    def remove(self, frame_id: int) -> None:
        """Remove o frame dos candidatos sem necessariamente expeli-lo como vítima."""
        pass


class BasePriorityReplacer(Replacer):
    """
    Implementação base que gerencia a ordem de desfixação, prioridades de retenção
    e fila preferencial de toss-immediate.
    """
    def __init__(self):
        # Mapeia frame_id para a ordem de desfixação.
        self._timestamps: Dict[int, int] = {}
        self._sequence = 0
        # Mapeia frame_id -> prioridade hierárquica
        self._priorities: Dict[int, int] = {}
        # Conjunto de frames desfixados com sinalização toss_immediate=True
        self._toss_immediate_frames: Set[int] = set()

    def pin(self, frame_id: int) -> None:
        self._timestamps.pop(frame_id, None)
        self._priorities.pop(frame_id, None)
        self._toss_immediate_frames.discard(frame_id)

    def unpin(
        self,
        frame_id: int,
        toss_immediate: bool = False,
        priority: int = PRIORITY_NORMAL,
    ) -> None:
        self._sequence += 1
        self._timestamps[frame_id] = self._sequence
        self._priorities[frame_id] = priority
        if toss_immediate:
            self._toss_immediate_frames.add(frame_id)
        else:
            self._toss_immediate_frames.discard(frame_id)

    def remove(self, frame_id: int) -> None:
        self.pin(frame_id)

    def size(self) -> int:
        return len(self._timestamps)


class LRUReplacer(BasePriorityReplacer):
    """
    Least Recently Used (LRU):
    1. Se houver frames desfixados com toss_immediate, expulsa um deles imediatamente.
    2. Caso contrário, identifica o menor nível de prioridade entre os candidatos
       (preservando nós de catálogo e índices de prioridade mais alta).
    3. Dentre os candidatos de menor prioridade, escolhe o de acesso mais antigo (menor timestamp).
    """
    def victim(self) -> Optional[int]:
        if not self._timestamps:
            return None

        # 1. Prioridade máxima de descarte: toss-immediate
        if self._toss_immediate_frames:
            # Dentre os toss-immediate, pega o de menor prioridade e mais antigo
            candidate_id = min(
                self._toss_immediate_frames,
                key=lambda fid: (self._priorities.get(fid, PRIORITY_NORMAL), self._timestamps[fid]),
            )
            self.pin(candidate_id)
            return candidate_id

        # 2. Retenção preferencial: menor nível de prioridade primeiro
        min_priority = min(self._priorities.values())
        candidates = [
            fid for fid, prio in self._priorities.items() if prio == min_priority
        ]

        # 3. Menor timestamp = menos recentemente usado
        victim_id = min(candidates, key=lambda fid: self._timestamps[fid])
        self.pin(victim_id)
        return victim_id


class MRUReplacer(BasePriorityReplacer):
    """
    Most Recently Used (MRU):
    1. Se houver frames com toss_immediate, expulsa um deles primeiro.
    2. Caso contrário, dentre os frames de menor prioridade, escolhe o de acesso
       mais recente (maior timestamp). Ideal para varreduras repetidas em laço (nested loops).
    """
    def victim(self) -> Optional[int]:
        if not self._timestamps:
            return None

        # 1. Toss-immediate prioritário
        if self._toss_immediate_frames:
            candidate_id = min(
                self._toss_immediate_frames,
                key=lambda fid: (self._priorities.get(fid, PRIORITY_NORMAL), -self._timestamps[fid]),
            )
            self.pin(candidate_id)
            return candidate_id

        # 2. Retenção preferencial: menor nível de prioridade primeiro
        min_priority = min(self._priorities.values())
        candidates = [
            fid for fid, prio in self._priorities.items() if prio == min_priority
        ]

        # 3. Maior timestamp = mais recentemente usado
        victim_id = max(candidates, key=lambda fid: self._timestamps[fid])
        self.pin(victim_id)
        return victim_id


class FIFOReplacer(BasePriorityReplacer):
    """
    First-In, First-Out (FIFO):
    Expulsa a página carregada há mais tempo no buffer pool, independentemente de
    reutilizações (hits) posteriores.
    1. Se houver frames com toss_immediate, expulsa um deles prioritariamente.
    2. Caso contrário, dentre os frames de menor prioridade, escolhe o de menor
       ordem de entrada (primeiro que entrou no buffer).
    """
    def __init__(self):
        super().__init__()
        self._insertion_order: Dict[int, int] = {}
        self._insertion_seq: int = 0

    def unpin(
        self,
        frame_id: int,
        toss_immediate: bool = False,
        priority: int = PRIORITY_NORMAL,
    ) -> None:
        super().unpin(frame_id, toss_immediate=toss_immediate, priority=priority)
        if frame_id not in self._insertion_order:
            self._insertion_seq += 1
            self._insertion_order[frame_id] = self._insertion_seq

    def remove(self, frame_id: int) -> None:
        super().remove(frame_id)
        self._insertion_order.pop(frame_id, None)

    def victim(self) -> Optional[int]:
        if not self._timestamps:
            return None

        if self._toss_immediate_frames:
            candidate_id = min(
                self._toss_immediate_frames,
                key=lambda fid: (
                    self._priorities.get(fid, PRIORITY_NORMAL),
                    self._insertion_order.get(fid, 0),
                ),
            )
            self.remove(candidate_id)
            return candidate_id

        min_priority = min(self._priorities.values())
        candidates = [
            fid for fid, prio in self._priorities.items() if prio == min_priority
        ]
        victim_id = min(candidates, key=lambda fid: self._insertion_order[fid])
        self.remove(victim_id)
        return victim_id


class ClockReplacer(BasePriorityReplacer):
    """
    Clock (Segunda Chance):
    Mantém um anel circular de frames com um ponteiro (mão do relógio) e um bit
    de referência por frame:
    - Ao desfixar, o bit de referência é ligado (1).
    - Ao buscar vítima, avança o ponteiro circularmente entre os frames de menor
      prioridade: se ref_bit == 1, zera o bit (segunda chance) e avança; se
      ref_bit == 0, seleciona o frame como vítima.
    """
    def __init__(self):
        super().__init__()
        self._ring: List[int] = []
        self._ref_bits: Dict[int, int] = {}
        self._hand: int = 0

    def pin(self, frame_id: int) -> None:
        super().pin(frame_id)

    def unpin(
        self,
        frame_id: int,
        toss_immediate: bool = False,
        priority: int = PRIORITY_NORMAL,
    ) -> None:
        super().unpin(frame_id, toss_immediate=toss_immediate, priority=priority)
        if frame_id not in self._ring:
            self._ring.append(frame_id)
        self._ref_bits[frame_id] = 0 if toss_immediate else 1

    def remove(self, frame_id: int) -> None:
        super().remove(frame_id)
        self._ref_bits.pop(frame_id, None)
        if frame_id in self._ring:
            idx = self._ring.index(frame_id)
            self._ring.pop(idx)
            if self._ring:
                if idx < self._hand:
                    self._hand -= 1
                self._hand %= len(self._ring)
            else:
                self._hand = 0

    def victim(self) -> Optional[int]:
        if not self._timestamps:
            return None

        if self._toss_immediate_frames:
            candidate_id = min(
                self._toss_immediate_frames,
                key=lambda fid: (self._priorities.get(fid, PRIORITY_NORMAL), self._timestamps[fid]),
            )
            self.remove(candidate_id)
            return candidate_id

        min_priority = min(self._priorities.values())
        n = len(self._ring)
        # No máximo 2 voltas completas garantem encontrar vítima (1ª zera ref_bit, 2ª expulsa).
        for _ in range(2 * n):
            fid = self._ring[self._hand]
            if fid in self._timestamps and self._priorities.get(fid) == min_priority:
                if self._ref_bits.get(fid, 0) == 1:
                    self._ref_bits[fid] = 0
                    self._hand = (self._hand + 1) % n
                else:
                    self.remove(fid)
                    return fid
            else:
                self._hand = (self._hand + 1) % n
        return None
