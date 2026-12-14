"""Bounded rounded-phone and articulated hand union in paper millimetres.

The union receives one penumbra/strength. It is a procedural illumination
approximation, not a world occluder, a photograph, or geometric visibility.
"""
import math
from .shadow_shapes import primitive_distance


def _capsule(x, y, a, b, radius):
    import numpy as np
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = np.clip(((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy), 0, 1)
    return radius-np.hypot(x-a[0]-t*dx, y-a[1]-t*dy)


def silhouette_distance(shadow, x, y):
    import numpy as np
    width, height = shadow['size_mm']; rx, ry = width/2, height/2
    if shadow['shape'] == 'phone_grip':
        from .phone_grip import grip_distance
        return grip_distance(shadow, x, y)
    if shadow['shape'] == 'phone':
        radius = shadow['corner_radius_mm']
        qx, qy = np.abs(x)-rx+radius, np.abs(y)-ry+radius
        return radius-np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))-np.minimum(np.maximum(qx, qy), 0)
    if shadow['shape'] != 'hand':
        return primitive_distance(shadow, x, y, rx, ry)
    if shadow['mirror']:
        x = -x
    # Smooth palm plus wrist, thumb, and two connected capsules per finger.
    distance = (1-np.sqrt((x/rx)**2+(y/ry)**2))*min(rx, ry)
    distance = np.maximum(distance, _capsule(x, y, (0, .4*height), (0, .85*height),
        width*shadow['wrist_width_fraction']/2))
    radius = width*shadow['finger_width_fraction']/2
    spacing = radius*2+shadow['finger_gap_mm']
    for i in range(4):
        origin = ((i-1.5)*spacing, -.3*height)
        angle = math.radians(shadow['finger_splay_degrees'][i])
        length = height*shadow['finger_lengths'][i]
        joint = (origin[0]+.55*length*math.sin(angle), origin[1]-.55*length*math.cos(angle))
        bent = angle+math.radians(shadow['finger_bend_degrees'][i])
        tip = (joint[0]+.45*length*math.sin(bent), joint[1]-.45*length*math.cos(bent))
        distance = np.maximum(distance, np.maximum(_capsule(x, y, origin, joint, radius),
            _capsule(x, y, joint, tip, radius*.9)))
    angle = math.radians(shadow['thumb_angle_degrees'])
    origin = (-.32*width, .05*height)
    tip = (origin[0]+height*shadow['thumb_length_fraction']*math.sin(angle),
        origin[1]-height*shadow['thumb_length_fraction']*math.cos(angle))
    return np.maximum(distance, _capsule(x, y, origin, tip, radius*1.2))


def metric_shadow_field(shadow, shape, paper_size_mm):
    import numpy as np
    from score_data_generator.optics.validation import vector
    paper_width, paper_height = vector(paper_size_mm, 2, 1, 2000, 'SHADOW_PAPER_MM')
    h, w = shape
    u = ((np.arange(w)+.5)/w-shadow['center_uv'][0])*paper_width
    v = ((np.arange(h)+.5)/h-shadow['center_uv'][1])*paper_height
    angle = math.radians(shadow['angle_degrees'])
    x = u[None, :]*math.cos(angle)+v[:, None]*math.sin(angle)
    y = -u[None, :]*math.sin(angle)+v[:, None]*math.cos(angle)
    distance = silhouette_distance(shadow, x, y)
    blend = np.clip(.5+distance/(2*shadow['softness_mm']), 0, 1)
    return (shadow['strength']*blend*blend*(3-2*blend)).astype(np.float32)
