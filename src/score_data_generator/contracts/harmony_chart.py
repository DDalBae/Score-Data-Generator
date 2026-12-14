"""Public, eventless harmony timeline. Its rational time has no implied instrument."""
from dataclasses import dataclass
from fractions import Fraction
import re

from .json_codec import canonical_sha256
from score_data_generator.notation.structured_harmony import text_for


SCHEMA = 'sdg_harmony_chart'


def _keys(obj, required, optional=()):
    if type(obj) is not dict or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError('HARMONY_CHART_FIELDS')


def _id(value):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,95}', value):
        raise ValueError('HARMONY_CHART_ID')
    return value


def _fraction(value):
    _keys(value, ('numerator', 'denominator'))
    n, d = value['numerator'], value['denominator']
    if type(n) is not int or type(d) is not int or d <= 0:
        raise ValueError('HARMONY_CHART_FRACTION')
    f = Fraction(n, d)
    if (f.numerator, f.denominator) != (n, d):
        raise ValueError('HARMONY_CHART_NONCANONICAL_FRACTION')
    return f


def _wire(f):
    return {'numerator': f.numerator, 'denominator': f.denominator}


def symbol_text(chord):
    return text_for({**chord, 'harmony_kind': 'no_chord' if chord['quality'] == 'none' else 'chord',
        'degrees': [], 'suffix_convention': 'letters'})


@dataclass(frozen=True, slots=True)
class ChartMeasure:
    measure_id: str
    number: int
    duration: Fraction

    def as_mapping(self):
        return dict(measure_id=self.measure_id, number=self.number, duration=_wire(self.duration))


@dataclass(frozen=True, slots=True)
class ChartAnchor:
    measure_index: int
    onset: Fraction


@dataclass(frozen=True, slots=True)
class ChartHarmony:
    harmony_id: str
    anchor: ChartAnchor
    duration: Fraction
    root_step: str | None
    root_alter: int
    quality: str
    bass_step: str | None
    bass_alter: int

    def as_mapping(self):
        return dict(harmony_id=self.harmony_id,
            anchor=dict(measure_index=self.anchor.measure_index, onset=_wire(self.anchor.onset)),
            duration=_wire(self.duration), root_step=self.root_step, root_alter=self.root_alter,
            quality=self.quality, bass_step=self.bass_step, bass_alter=self.bass_alter)


@dataclass(frozen=True, slots=True)
class HarmonyChart:
    score_id: str
    measures: tuple[ChartMeasure, ...]
    harmonies: tuple[ChartHarmony, ...]
    realization_sha256: str | None = None

    @classmethod
    def from_mapping(cls, value):
        """Normalize an explicit chart request; order, spelling and exact time are binding."""
        _keys(value, ('schema_version','score_id','measures','harmonies'), ('realization_sha256',))
        if value['schema_version'] != SCHEMA:
            raise ValueError('HARMONY_CHART_SCHEMA')
        digest = value.get('realization_sha256')
        if 'realization_sha256' in value and (type(digest) is not str or not re.fullmatch('[a-f0-9]{64}', digest)):
            raise ValueError('HARMONY_CHART_REALIZATION_DIGEST')
        if (type(value['measures']) is not list or not 1 <= len(value['measures']) <= 64
                or type(value['harmonies']) is not list or not 1 <= len(value['harmonies']) <= 512):
            raise ValueError('HARMONY_CHART_CARDINALITY')
        score_id = _id(value['score_id'])
        ids = {score_id}
        measures, prefixes, t = [], [], Fraction()
        for i, row in enumerate(value['measures'], 1):
            _keys(row, ('measure_id', 'number', 'duration'))
            ident, length = _id(row['measure_id']), _fraction(row['duration'])
            if type(row['number']) is not int or row['number'] != i or ident in ids or not 0 < length <= 4:
                raise ValueError('HARMONY_CHART_MEASURE')
            ids.add(ident)
            measures.append(ChartMeasure(ident, i, length))
            prefixes.append(t)
            t += length
        previous_end, harmonies = Fraction(), []
        for row in value['harmonies']:
            _keys(row, ('harmony_id','anchor','duration','root_step','root_alter','quality','bass_step','bass_alter'))
            _keys(row['anchor'], ('measure_index','onset'))
            i, onset = row['anchor']['measure_index'], _fraction(row['anchor']['onset'])
            ident, length = _id(row['harmony_id']), _fraction(row['duration'])
            if type(i) is not int or not 1 <= i <= len(measures) or not 0 <= onset < measures[i-1].duration:
                raise ValueError('HARMONY_CHART_ANCHOR')
            start = prefixes[i-1] + onset
            if ident in ids or start < previous_end or not 0 < length <= t-start:
                raise ValueError('HARMONY_CHART_TIME_OR_OWNER')
            ids.add(ident)
            previous_end = start + length
            for field in ('root', 'bass'):
                step, alter = row[field+'_step'], row[field+'_alter']
                if (type(alter) is not int or alter not in (-1,0,1)
                        or step is None and alter != 0 or step is not None and
                        (type(step) is not str or step not in tuple('abcdefg'))):
                    raise ValueError('HARMONY_CHART_SPELLING')
            if (row['quality'] == 'none') != (row['root_step'] is None) or row['quality'] == 'none' and row['bass_step'] is not None:
                raise ValueError('HARMONY_CHART_ROOT')
            symbol_text(row)
            harmonies.append(ChartHarmony(ident, ChartAnchor(i, onset), length,
                row['root_step'], row['root_alter'], row['quality'], row['bass_step'], row['bass_alter']))
        return cls(score_id, tuple(measures), tuple(harmonies), digest)

    def as_mapping(self):
        return dict(schema_version=SCHEMA, score_id=self.score_id,
            measures=[m.as_mapping() for m in self.measures], harmonies=[h.as_mapping() for h in self.harmonies],
            **({'realization_sha256': self.realization_sha256} if self.realization_sha256 is not None else {}))

    @property
    def semantic_sha256(self):
        return canonical_sha256(self.as_mapping())
