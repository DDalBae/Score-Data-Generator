"""Shared signed interior fields; normalized UV and metric callers choose units."""
import math


def primitive_distance(shadow, x, y, rx, ry):
    import numpy as np
    kind = shadow['shape']
    if kind == 'soft_patch':
        return (1-np.sqrt((x/rx)**2+(y/ry)**2))*min(rx, ry)
    if kind == 'curved_edge':
        phase = math.radians(shadow['phase_degrees'])
        return x-shadow['curvature']*rx*np.sin(math.pi*y/ry+phase)
    if kind == 'band_array':
        period = 2*rx/shadow['band_count']
        folded = np.abs((x+period/2)%period-period/2)
        return np.minimum(period*shadow['fill_fraction']/2-folded,
            (1-np.sqrt((x/rx)**2+(y/ry)**2))*min(rx, ry))
    theta = np.arctan2(y/ry, x/rx); phase = math.radians(shadow['phase_degrees'])
    boundary = 1+shadow['irregularity']*(.6*np.cos(3*theta+phase)+.4*np.sin(5*theta-phase))
    return (boundary-np.sqrt((x/rx)**2+(y/ry)**2))*min(rx, ry)
