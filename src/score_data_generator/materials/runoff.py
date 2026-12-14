"""Pure seed and bounded heading plan for an opt-in single runoff path."""
from hashlib import sha256
import math
import random

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.optics.instance_ids import material_stream_seed

MODEL = 'bounded-single-runoff-heading-v1'
SEED_POLICY = 'paper-runoff-path-streams-v1'
STRATA = (0, 7, 3, 4, 1, 6, 2, 5)


def path_seed(master_seed, realization_key, instance_id, path_variant):
    # Reuse the material ID/seed/variant validator without extending its streams.
    material_stream_seed(master_seed, realization_key, instance_id, 'shape', path_variant)
    payload = {'policy':SEED_POLICY, 'master_seed':master_seed,
        'realization_key':realization_key, 'instance_id':instance_id,
        'path_variant':path_variant}
    return int.from_bytes(sha256(canonical_json_bytes(payload)).digest()[:8], 'big')


def plan_runoff(master_seed, realization_key, instance_id, runoff):
    variant = runoff['path_variant']
    seed = path_seed(master_seed, realization_key, instance_id, variant)
    r0, r1, r2, r3, r4, r5 = _draws(seed)
    j = STRATA[variant % 8]
    sigma = -1 if r5 < .5 else 1
    turn = runoff['max_turn_degrees']
    t = math.radians(turn)
    if runoff['profile'] == 'single_bend':
        z0 = (j + .15 + .70*r0)/8
        a = .04 + .64*z0
        b = a + .12 + .12*r1
        knots = [0., a, b, 1.]
        headings = [-sigma*t, -sigma*t, sigma*t, sigma*t]
    elif runoff['profile'] == 'meander':
        z1 = (j + .15 + .70*r2)/8
        z2 = ((3*j)%8 + .15 + .70*r3)/8
        a = .025 + .40*z1
        b = a + .10 + .04*r0
        c = .64 + .12*z2
        d = c + .10 + .04*r1
        beta = .80 + .20*r4
        knots = [0., a, b, c, d, 1.]
        headings = [sigma*t, sigma*t, -sigma*beta*t,
            -sigma*beta*t, sigma*t, sigma*t]
    else:
        raise ValueError('LIQUID_RUNOFF_PROFILE')
    return {'model':MODEL, 'seed_policy':SEED_POLICY, 'path_seed':seed,
        'profile':runoff['profile'], 'path_variant':variant,
        'max_turn_degrees':turn, 'sigma':sigma,
        'knots':knots, 'heading_radians':headings}


def _draws(seed):
    rng = random.Random(seed)
    return tuple(rng.random() for _ in range(6))


def smoothstep(t):
    t = min(1., max(0., t))
    return t*t*t*(10+t*(-15+6*t))


def heading_at(plan, s):
    knots, headings = plan['knots'], plan['heading_radians']
    s = min(1., max(0., s))
    for i in range(len(knots)-1):
        if s <= knots[i+1]:
            t = (s-knots[i])/(knots[i+1]-knots[i])
            return headings[i] + (headings[i+1]-headings[i])*smoothstep(t)
    return headings[-1]
