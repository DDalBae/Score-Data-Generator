"""Portable finite connected morphology and contact plans for episodes-v2.

Synthetic style distributions, not calibrated fluid or drying physics. Blobs
attach constructively to parents; no visual seed search or raster connector.
"""
import math
import random

MODEL = 'connected-dry-liquid-morphology-v2'


def _pool(rng, family):
    count = rng.randint(3, 5) if family == 0 else rng.randint(6, 9) if family == 1 else rng.randint(7, 11)
    blobs = [[0., 0., rng.uniform(.42, .62), rng.uniform(.75, 1.15), rng.uniform(-math.pi, math.pi)]]
    parents = [-1]
    heading = rng.uniform(-math.pi, math.pi)
    for i in range(1, count):
        parent = i-1 if family == 1 else rng.randrange(i)
        px, py, pr, ps, _ = blobs[parent]
        r, stretch = rng.uniform(.26, .50), rng.uniform(.65, 1.3)
        angle = heading+rng.uniform(-.65, .65) if family == 1 else rng.uniform(-math.pi, math.pi)
        # Both ellipses contain these inscribed disks, so overlap is guaranteed.
        distance = rng.uniform(.42, .72)*(pr*min(1., ps)+r*min(1., stretch))
        blobs.append([px+distance*math.cos(angle), py+distance*math.sin(angle), r, stretch, rng.uniform(-math.pi, math.pi)])
        parents.append(parent)
    # Bound support without whitening the axis/skew differences under audit.
    extent = max(math.hypot(x, y)+r*max(1., s) for x,y,r,s,_ in blobs)
    scale = 1.15/extent
    return [[x*scale,y*scale,r*scale,s,a] for x,y,r,s,a in blobs], parents


def shape_plan(seed, variant, effect):
    rng = random.Random(seed)
    family = variant % 3
    blobs, parents = _pool(rng, family)
    satellites = []
    if effect == 'liquid_splash':
        for _ in range(rng.randint(4, 20)):
            angle, distance = rng.uniform(-math.pi, math.pi), rng.uniform(1.30, 1.90)
            satellites.append([distance*math.cos(angle), distance*math.sin(angle),
                rng.uniform(.07, .15), rng.uniform(.70, 1.45), angle])
    # Each gap is finite, separated, and narrower than a quadrant.
    gaps = []
    phase = rng.uniform(-math.pi, math.pi)
    for i in range(variant % 4):
        gaps.append([phase+i*2*math.pi/3+rng.uniform(-.2,.2), rng.uniform(.08,.25)])
    end_blobs, end_parents = _pool(rng, (family+1)%3)
    return {'model':MODEL, 'family':('compact-coalesced','elongated-chain','branched-coalesced')[family],
        'blobs':blobs, 'parents':parents, 'satellites':satellites,
        'ring_aspect':rng.uniform(.94,1.06), 'ring_width_mm':rng.uniform(.70,1.50),
        'ring_gaps':gaps, 'ring_phase':phase, 'ring_waves':[rng.uniform(-.018,.018) for _ in range(3)],
        'shore_fraction':rng.uniform(.013,.027), 'retreat_fraction':rng.uniform(.035,.11),
        'retreat_amount':rng.uniform(.08,.40), 'shore_phase':rng.uniform(-math.pi,math.pi),
        'width_fraction':rng.uniform(.085,.19), 'width_modulation':rng.uniform(.12,.32),
        'width_phase':rng.uniform(-math.pi,math.pi), 'width_cycles':rng.randint(1,3),
        'end_pool_scale':rng.uniform(.28,.65), 'end_blobs':end_blobs, 'end_parents':end_parents}


def ring_radius(theta, shape):
    return 1+sum(a*math.sin((i+2)*theta+shape['ring_phase']) for i,a in enumerate(shape['ring_waves']))


def ring_gap_weight(theta, shape):
    return min((min(1., max(0., (abs(math.atan2(math.sin(theta-a),math.cos(theta-a)))-w)/.08))
        for a,w in shape['ring_gaps']), default=1.)


def contact_anchor(plan, direction):
    shape = plan['morphology']
    theta = math.atan2(direction[1]*plan['page_aspect']/shape['ring_aspect'], direction[0])
    # A bounded angular chart search selects the nearest fully positive arc.
    choices = [theta+2*math.pi*i/64 for i in range(64)]
    valid = [t for t in choices if ring_gap_weight(t,shape) == 1.]
    if not valid:
        raise ValueError('LIQUID_MORPHOLOGY_CUP_NO_CONTACT')
    theta = min(valid,key=lambda t:(abs(math.atan2(math.sin(t-theta),math.cos(t-theta))),t))
    radial = ring_radius(theta,shape)
    return [plan['center_uv'][0]+radial*math.cos(theta)*plan['radius_page_width'],
        plan['center_uv'][1]+radial*math.sin(theta)*shape['ring_aspect']*plan['radius_page_width']/plan['page_aspect']]


def minimum_feature_mm(plan):
    shape = plan['morphology']; radius = plan['radius_page_width']*210.
    values = [2*radius*shape['width_fraction']]
    values.extend(2*r*min(1.,s)*radius for _,_,r,s,_ in shape['satellites'])
    if plan['effect']=='coffee_ring': values.append(shape['ring_width_mm'])
    return min(values)
