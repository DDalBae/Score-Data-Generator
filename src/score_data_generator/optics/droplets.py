"""Deterministic compact paper-UV droplet plans; no gravity/transport owner."""
import math
import random
from .appearance_policy import normalize_droplets
from .validation import seed as validate_seed,integer


def plan_droplets(policy,*,seed,source_size):
    policy=normalize_droplets(policy);validate_seed(seed)
    w,h=(integer(v,2,16384,'DROPLET_SOURCE_SIZE') for v in source_size)
    if policy is None or policy['strength']==0:return []
    rng=random.Random(seed);aspect=h/w;x0,y0,x1,y1=policy['region_uv'];count=policy['cluster_count']
    columns=math.ceil(math.sqrt(count));rows=math.ceil(count/columns);result=[]
    for cluster in range(count):
        cx=x0+(cluster%columns+.5+rng.uniform(-.2,.2))*(x1-x0)/columns
        cy=y0+(cluster//columns+.5+rng.uniform(-.2,.2))*(y1-y0)/rows
        for index in range(policy['drops_per_cluster']):
            # Some neighbors coalesce; others remain separate, including a
            # small isolated satellite. There is no distinguished central pool.
            distance=policy['spread_uv']*(.15 if index%3==0 else rng.uniform(.35,1.))
            angle=rng.uniform(0,2*math.pi)
            u=min(.99,max(.01,cx+distance*math.cos(angle)))
            v=min(.99,max(.01,cy+distance*math.sin(angle)/aspect))
            radius=policy['radius_uv']*rng.uniform(.45,1.5)
            rx,ry=radius,radius*rng.uniform(.75,1.2)/aspect
            result.append({'cluster_index':cluster,'drop_index':index,'center_uv':[u,v],
                'radius_uv':[rx,ry],'support_box_uv':[max(0.,u-rx),max(0.,v-ry),min(1.,u+rx),min(1.,v+ry)]})
    return result
