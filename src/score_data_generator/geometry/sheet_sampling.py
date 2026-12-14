"""Portable directional footprints and shared bilinear sample arithmetic.

NumPy is loaded only when sampling arrays. No image, renderer, or execution
dependency is needed to reconstruct the geometric sampling contract.
"""
import math


def directional_counts(transform):
    """Original conservative per-triangle inverse derivative column norms."""
    from .page_map import RADIAL_MAP_KIND
    if getattr(transform, "kind", None) == RADIAL_MAP_KIND:
        return _radial_directional_counts(transform)
    result=[]
    for tid,ids in enumerate(transform.surface.triangle_indices):
        rows=[]
        for i in ids:
            j=transform._jacobian_triangle(tid,*transform.surface.vertex_uv[i])
            det=j[0][0]*j[1][1]-j[0][1]*j[1][0]
            rows.append(((j[1][1]/det,-j[0][1]/det),(-j[1][0]/det,j[0][0]/det)))
        depths=[transform.vertex_depths[i] for i in ids]
        # Inverse denominator is reciprocal depth. Preserve the previous
        # numerator hull and positive-depth square arithmetic exactly.
        entries=[[max(abs(row[r][c])/d**2 for row,d in zip(rows,depths))*max(depths)**2 for c in range(2)] for r in range(2)]
        counts=tuple(max(1,math.ceil(math.hypot(entries[0][c],entries[1][c])-1e-10)) for c in range(2))
        if max(counts)>8: raise ValueError("SHEET_DIRECTIONAL_FOOTPRINT_BUDGET")
        result.append(counts)
    return tuple(result)


def _radial_directional_counts(transform):
    """Bounds for J_ideal^-1 J_radial^-1 / fit, separately for each axis.

    Diagonal inverse radial entries lie between reciprocal eigenvalues; the
    off-diagonal is bounded by |2t(k1+2k2t)|/(2*f*g) throughout the disk.
    The old projective numerator hull remains the ideal-map authority.
    """
    ideal = transform.ideal
    proof = transform.radial_certificate
    f, g = proof["tangential_eigenvalue_range"][0], proof["radial_eigenvalue_range"][0]
    radius2 = proof["squared_radius_interval"][1]
    diagonal = 1/min(f, g)
    off = radius2*(abs(transform.k1)+2*abs(transform.k2)*radius2)/(f*g)
    result = []
    for tid, ids in enumerate(ideal.surface.triangle_indices):
        rows = []
        for i in ids:
            j = ideal._jacobian_triangle(tid, *ideal.surface.vertex_uv[i])
            det = j[0][0]*j[1][1]-j[0][1]*j[1][0]
            rows.append(((j[1][1]/det, -j[0][1]/det), (-j[1][0]/det, j[0][0]/det)))
        depths = [ideal.vertex_depths[i] for i in ids]
        entries = [[max(abs(row[r][c])/d**2 for row, d in zip(rows, depths))*max(depths)**2
                    for c in range(2)] for r in range(2)]
        composed = [[(entries[r][c]*diagonal+entries[r][1-c]*off)/transform.fit_scale for c in range(2)] for r in range(2)]
        counts = tuple(max(1, math.ceil(math.hypot(composed[0][c], composed[1][c])-1e-10)) for c in range(2))
        if max(counts) > 8: raise ValueError("RADIAL_DIRECTIONAL_FOOTPRINT_BUDGET")
        result.append(counts)
    return tuple(result)


def bilinear_plan(sx,sy,shape):
    """Build one readonly index/weight tuple for all identically framed roles."""
    import numpy as np
    h,w=shape
    x=np.clip(np.nan_to_num(sx,nan=.5)-.5,0,w-1)
    y=np.clip(np.nan_to_num(sy,nan=.5)-.5,0,h-1)
    x0,y0=np.floor(x).astype(np.int32),np.floor(y).astype(np.int32)
    x1,y1=np.minimum(x0+1,w-1),np.minimum(y0+1,h-1)
    tx,ty=x-x0,y-y0
    result=x0,y0,x1,y1,tx,ty
    for array in result: array.flags.writeable=False
    return result


def bilinear_samples(source,plan):
    """Gather a role without changing its original multiply/add order."""
    x0,y0,x1,y1,tx,ty=plan
    if source.ndim==3: tx,ty=tx[...,None],ty[...,None]
    return (source[y0,x0]*(1-tx)+source[y0,x1]*tx)*(1-ty)+(source[y1,x0]*(1-tx)+source[y1,x1]*tx)*ty


def bilinear_gather_plan(plan, width):
    """Share four addresses and complementary weights across framed fields.

    The legacy six-array plan remains the public point-sampling interface.
    These transient arrays live for one selected tile query, not a full image
    or an operation cache. Integer address construction changes no float math.
    """
    import numpy as np
    x0,y0,x1,y1,tx,ty=plan
    top,bottom=y0.astype(np.intp)*width,y1.astype(np.intp)*width
    return top+x0,top+x1,bottom+x0,bottom+x1,tx,ty,1-tx,1-ty


def bilinear_gather(flat_source, plan):
    """Original four-tap arithmetic on preflattened scalar or RGB fields."""
    i00,i01,i10,i11,tx,ty,rx,ry=plan
    if flat_source.ndim==2:
        tx,ty,rx,ry=(a[...,None] for a in (tx,ty,rx,ry))
    import numpy as np
    # Keep each multiply/add and the legacy promotion order. Only newly
    # allocated intermediates are mutated; source and shared plan stay readonly.
    top = flat_source[i00]*rx
    np.add(top, flat_source[i01]*tx, out=top)
    np.multiply(top, ry, out=top)
    bottom = flat_source[i10]*rx
    np.add(bottom, flat_source[i11]*tx, out=bottom)
    np.multiply(bottom, ty, out=bottom)
    np.add(top, bottom, out=top)
    return top
