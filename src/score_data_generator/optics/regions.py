"""Observed raster support components via row runs, with no image dependency."""


def support_components(mask):
    """Count four-connected components of the supplied actual boolean support."""
    import numpy as np
    parent=[];previous=[]
    def root(index):
        while parent[index]!=index:
            parent[index]=parent[parent[index]];index=parent[index]
        return index
    for row in mask:
        edges=np.flatnonzero(np.diff(np.r_[False,row,False].astype(np.int8)))
        current=[];offset=0
        for first,last in zip(edges[::2],edges[1::2]):
            identity=len(parent);parent.append(identity)
            while offset<len(previous) and previous[offset][1]<=first:offset+=1
            index=offset
            while index<len(previous) and previous[index][0]<last:
                other=previous[index][2];parent[root(other)]=root(identity);index+=1
            current.append((first,last,identity))
        previous=current
    return len({root(i) for i in range(len(parent))})
