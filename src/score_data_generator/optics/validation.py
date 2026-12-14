"""Small strict scalar admission shared by the new optical policies."""
from copy import deepcopy
import math


def fields(value, defaults, name):
    if type(value) is not dict or set(value)-set(defaults):
        raise ValueError('OPTICS_'+name+'_FIELDS')
    return {**deepcopy(defaults), **deepcopy(value)}


def number(value, low, high, name):
    if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError('OPTICS_'+name)
    return float(value)


def integer(value, low, high, name):
    if type(value) is not int or not low<=value<=high:
        raise ValueError('OPTICS_'+name)
    return value


def vector(value, length, low, high, name, *, unit=False):
    if type(value) not in (list,tuple) or len(value)!=length:
        raise ValueError('OPTICS_'+name)
    result=[number(v,low,high,name) for v in value]
    if unit:
        magnitude=math.hypot(*result)
        if magnitude<1e-12:raise ValueError('OPTICS_'+name+'_ZERO')
        if abs(magnitude-1)>1e-12:result=[v/magnitude for v in result]
    return result


def choice(value, options, name):
    if type(value) is not str or value not in options:
        raise ValueError('OPTICS_'+name)
    return value


def seed(value):
    return integer(value,0,2**63-1,'SEED')
