"""Finite correlated deposition plans; not a mass-conserving spray solver."""
import math
from .validation import fields, choice, vector, number, integer
from .instance_ids import instance_rng
from .splatter_policy import AREA_POLICY, normalize_area_splatter


def normalize_deposition(value):
    result = fields(value, {'mode': 'brush-fan', 'count': 24, 'origin_uv': [.15, .5],
        'angle_degrees': 0., 'cone_degrees': 32., 'distance_uv': [.05, .7],
        'sweep_uv': .08, 'radius_uv': [.0015, .013], 'cluster_count': 3}, 'DEPOSITION')
    result['mode'] = choice(result['mode'], {'brush-fan', 'sparse', 'few-clusters'}, 'DEPOSITION_MODE')
    result['count'] = integer(result['count'], 1, 96, 'DEPOSITION_COUNT')
    result['origin_uv'] = vector(result['origin_uv'], 2, -.2, 1.2, 'DEPOSITION_ORIGIN')
    for name, lo, hi in [('angle_degrees', -180, 180), ('cone_degrees', 2, 90), ('sweep_uv', 0, .3)]:
        result[name] = number(result[name], lo, hi, 'DEPOSITION_' + name.upper())
    for name, lo, hi in [('distance_uv', .005, 1.5), ('radius_uv', .0005, .025)]:
        result[name] = vector(result[name], 2, lo, hi, 'DEPOSITION_' + name.upper())
        if result[name][0] >= result[name][1]:
            raise ValueError('OPTICS_DEPOSITION_INTERVAL')
    result['cluster_count'] = integer(result['cluster_count'], 1, 8, 'DEPOSITION_CLUSTERS')
    if result['mode'] == 'few-clusters' and not 2*result['cluster_count'] <= result['count'] <= 5*result['cluster_count']:
        raise ValueError('OPTICS_DEPOSITION_LOCAL_CLUSTER_SIZE')
    return result


def realize_deposition(value, seed):
    """Position, elongation and radius share axial distance; IDs isolate draws."""
    plan = normalize_deposition(value)
    axis = math.radians(plan['angle_degrees']); drops = []
    clusters = []
    for index in range(plan['cluster_count']):
        rng = instance_rng(seed, 'deposition-centers', f'cluster-{index+1:02d}')
        for _ in range(64):
            center = [rng.uniform(.08, .92), rng.uniform(.08, .92)]
            if all(math.dist(center, old) > .17 for old in clusters):
                clusters.append(center); break
        else:
            raise ValueError('OPTICS_DEPOSITION_CLUSTER_PLACEMENT_BOUND')
    for index in range(plan['count']):
        name = f'drop-{index+1:02d}'
        rng = instance_rng(seed, 'deposition-drops', name)
        if plan['mode'] == 'brush-fan':
            for _ in range(64):
                distance = rng.uniform(*plan['distance_uv'])
                fraction = (distance-plan['distance_uv'][0])/(plan['distance_uv'][1]-plan['distance_uv'][0])
                angle = axis+math.radians(rng.uniform(-.5, .5)*plan['cone_degrees'])
                sweep = rng.uniform(-.5, .5)*plan['sweep_uv']
                center = [plan['origin_uv'][0]+distance*math.cos(angle)-sweep*math.sin(axis),
                    plan['origin_uv'][1]+distance*math.sin(angle)+sweep*math.cos(axis)]
                if all(.02 <= n <= .98 for n in center): break
            else: raise ValueError('OPTICS_DEPOSITION_FAN_PLACEMENT_BOUND')
            large = plan['radius_uv'][1]*(1-.6*fraction)
            radius = max(plan['radius_uv'][0], large*rng.uniform(.4, 1.))
            elongation = 1.15+1.2*fraction
            direction = math.degrees(angle)+rng.uniform(-6, 6)
            cluster = 'fan'
        else:
            fraction = rng.random()
            radius = rng.uniform(*plan['radius_uv']); elongation = rng.uniform(1., 1.45)
            direction = rng.uniform(-180, 180)
            if plan['mode'] == 'sparse':
                center = [rng.uniform(.03, .97), rng.uniform(.03, .97)]; cluster = f'isolated-{index+1:02d}'
            else:
                group = index % plan['cluster_count']
                center = [v+rng.uniform(-.02, .02) for v in clusters[group]]
                cluster = f'cluster-{group+1:02d}'
        shape = 'doublet' if plan['mode'] == 'few-clusters' and index % 3 == 0 else 'irregular_rim' if index % 5 == 0 else 'single'
        drop = {'drop_id': name, 'cluster_id': cluster, 'shape': shape,
            'kind': 'water' if index % 3 == 1 else 'coffee', 'center_uv': center,
            'radius_uv': [min(.04, radius*elongation), max(.0005, radius)],
            'angle_degrees': (direction+180)%360-180,
            'concentration': rng.uniform(.45, .75), 'drying_fraction': rng.uniform(.55, 1.),
            'moisture': rng.uniform(.15, .65) if index % 3 == 1 else 0.}
        if shape == 'doublet': drop['lobe_separation'] = rng.uniform(.7, 1.4)
        if shape == 'irregular_rim': drop.update(irregularity=rng.uniform(.12, .26), phase_degrees=rng.uniform(-180, 180))
        drops.append(drop)
    return normalize_area_splatter({'policy_id': AREA_POLICY, 'strength': .8, 'drops': drops})
