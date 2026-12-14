"""Continuous compact drop kernel shared by center and area quadrature."""
import math


def drop_kernel(drop, x, y, strength):
    import numpy as np
    if drop['shape']=='doublet':
        offset=drop['lobe_separation']/2
        q=np.minimum((x-offset)**2+y*y,(x+offset)**2+y*y)
    elif drop['shape']=='irregular_rim':
        theta=np.arctan2(y,x);phase=math.radians(drop['phase_degrees'])
        boundary=1+drop['irregularity']*(.6*np.cos(3*theta+phase)+.4*np.sin(5*theta-phase))
        q=(x*x+y*y)/(boundary*boundary)
    else:q=x*x+y*y
    inside=q<1;q=np.minimum(q,1)
    support=((1-q)**2*(1+2*q)*inside*strength).astype(np.float32)
    rim=(729/16*q**4*(1-q)**2*inside*drop['drying_fraction']*strength).astype(np.float32)
    return support, rim
