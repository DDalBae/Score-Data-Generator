"""One attached phone/hand silhouette; no opaque camera occlusion.

The coordinates are phone-local paper millimetres. Occluder primitives are
unioned before a single penumbra, so the palm/phone intersection cannot get
artificially darker. This is a bounded procedural grip, not a human model.
"""
import math


def grip_distance(shadow, x, y):
    import numpy as np
    from .shadow_silhouettes import _capsule
    from score_data_generator.optics.phone_grip_policy import TWO_HAND_POLICY
    if shadow.get('rig_policy') == TWO_HAND_POLICY:
        return _two_hand_distance(shadow, x, y)
    width, height = shadow["size_mm"]
    if shadow["handedness"] == "left":
        x = -x
    radius = shadow["corner_radius_mm"]
    qx, qy = np.abs(x)-width/2+radius, np.abs(y)-height/2+radius
    distance = radius-np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))-np.minimum(np.maximum(qx, qy), 0)
    scale = shadow["hand_scale"]
    grip_y = height*shadow["grip_height_fraction"]
    palm_x, palm_y = .22*width, grip_y+.23*height
    rx, ry = .45*width*scale, .25*height*scale
    palm = (1-np.hypot((x-palm_x)/rx, (y-palm_y)/ry))*min(rx, ry)
    distance = np.maximum(distance, palm)
    # Four bent fingers wrap around the same left phone edge. Their proximal
    # parts are hidden inside the phone union; only the wrapped tips protrude.
    for n, length in enumerate((1., .95, .86, .72)):
        yy = grip_y+(n-1.5)*.09*height*scale
        tip_x = -width/2-.10*width*scale*length
        joint = (-.26*width, yy+.10*height)
        origin = (palm_x-.08*width, palm_y-.02*n*height)
        finger = .065*width*scale
        distance = np.maximum(distance, _capsule(x, y, origin, joint, finger*1.15))
        distance = np.maximum(distance, _capsule(x, y, joint, (tip_x, yy), finger))
    # The thumb grips the right side; its base is attached to the palm.
    distance = np.maximum(distance, _capsule(x, y, (palm_x+.12*width, palm_y),
        (.48*width, grip_y-.04*height), .095*width*scale))
    angle = math.radians(shadow["wrist_angle_degrees"])
    origin = (palm_x+.10*width, palm_y+.10*height)
    tip = (origin[0]+.60*height*math.sin(angle), origin[1]+.60*height*math.cos(angle))
    return np.maximum(distance, _capsule(x, y, origin, tip, .20*width*scale))


def _two_hand_distance(shadow, x, y):
    """Union before filtering, never two separately attenuating shadow instances.

    Each single-hand field includes the same rounded phone. Max is idempotent,
    so their union contains one phone, even where both hands contact it.
    """
    import numpy as np
    common = {k: v for k, v in shadow.items() if k != 'hands'}
    common['rig_policy'] = 'connected-phone-hand-v1'
    left, right = shadow['hands']
    return np.maximum(grip_distance({**common, **left}, x, y),
                      grip_distance({**common, **right}, x, y))
