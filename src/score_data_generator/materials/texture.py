"""Pure correlated material texture; historical arithmetic is unchanged."""


def correlated_scalar(x, y, seed, scale=12.):
    """Portable scalar counterpart for metadata-only analytic contact solving."""
    import math
    a,b=(x*.819+y*.574)*scale+31.4,(-x*.574+y*.819)*scale+17.7
    i,j=math.floor(a),math.floor(b)
    u,v=a-i,b-j
    u,v=u*u*u*(u*(u*6-15)+10),v*v*v*(v*(v*6-15)+10)
    def hashed(dx,dy):
        n=(i+dx)*374761393+(j+dy)*668265263+(seed%2**30)*144269
        n=((n^(n>>13))*1274126177)&0x7fffffff
        return (n^(n>>16))/2147483647.
    return ((1-u)*hashed(0,0)+u*hashed(1,0))*(1-v)+((1-u)*hashed(0,1)+u*hashed(1,1))*v

def correlated_field(x, y, seed, scale=12.):
    """Rotated quintic value noise with stable integer hashing; no image tiles."""
    import numpy as np
    a, b = (x * .819 + y * .574) * scale + 31.4, (-x * .574 + y * .819) * scale + 17.7
    i, j = np.floor(a).astype(np.int64), np.floor(b).astype(np.int64)
    u, v = a - i, b - j
    u, v = u*u*u*(u*(u*6 - 15) + 10), v*v*v*(v*(v*6 - 15) + 10)
    def hashed(dx, dy):
        n = (i + dx) * 374761393 + (j + dy) * 668265263 + (seed % 2**30) * 144269
        n = ((n ^ (n >> 13)) * 1274126177) & 0x7fffffff
        return (n ^ (n >> 16)) / 2147483647.
    return ((1 - u) * hashed(0, 0) + u * hashed(1, 0)) * (1 - v) + ((1 - u) * hashed(0, 1) + u * hashed(1, 1)) * v


