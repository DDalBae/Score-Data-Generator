"""Logical sensor integration, independent noise/compression and final clipping."""
import io
from hashlib import sha256
from score_data_generator.optics.camera_policy import normalize_sensor,sensor_roles,logical_sensor_size
from score_data_generator.optics.validation import seed as validate_seed
from score_data_generator.optics.radiance import linear_rgb,count
from .lens_haze import apply_lens


def apply_sensor(rgb_radiance,sensor,*,seed,counters=None):
    import numpy as np
    from score_data_generator.optics.filters import finite_blur,sensor_integrate,restore_grid
    image=linear_rgb(rgb_radiance);policy=normalize_sensor(sensor);validate_seed(seed)
    h,w=image.shape[:2];logical=logical_sensor_size([w,h],policy);order=[]
    active=policy is not None and policy['strength']>0
    options=policy if active else normalize_sensor({})
    strength=options['strength']
    focus=options['focus_sigma_px']*strength
    if focus:
        image=finite_blur(image,[focus*w/logical[0],focus*h/logical[1]],counters=counters)
        order.append('optical_focus_finite_psf_on_stored_grid')
    signal=sensor_integrate(image,logical,counters=counters)
    if logical!=[w,h]:order.append('pixel_edge_area_integration_to_logical_sensor')
    exposure=1+strength*(options['exposure']-1)
    signal=signal*exposure if exposure!=1 else signal
    if exposure!=1:order.append('logical_sensor_exposure')
    for name in ('read_noise_std','shot_noise'):
        amount=options[name]*strength
        if amount:
            noise_seed=int.from_bytes(sha256(f'{seed}/{name}'.encode()).digest()[:8],'big')
            noise=np.random.default_rng(noise_seed).normal(0,amount,signal.shape).astype(np.float32)
            if name=='shot_noise':noise*=np.sqrt(np.maximum(signal,0))
            signal=signal+noise;order.append(name+'_on_logical_grid');count(counters,'sensor_noise_draws',signal.size)
    saturation=np.any(signal>=1,axis=2).astype(np.float32)
    clipped=np.clip(signal,0,1).astype(np.float32);order.append('final_sensor_clip')
    quality=options['jpeg_quality']
    if quality is not None:
        from PIL import Image
        from .dried_pigment import srgb_to_linear
        srgb=np.where(clipped<=.0031308,12.92*clipped,1.055*np.power(clipped,1/2.4)-.055)
        encoded=io.BytesIO();Image.fromarray(np.rint(srgb*255).clip(0,255).astype(np.uint8)).save(encoded,format='JPEG',quality=quality,subsampling=2)
        with Image.open(io.BytesIO(encoded.getvalue())) as decoded:clipped=srgb_to_linear(np.asarray(decoded.convert('RGB'))).astype(np.float32)
        count(counters,'sensor_jpeg_encodes');count(counters,'sensor_jpeg_decodes');order.append('logical_grid_srgb_jpeg_roundtrip')
    result=restore_grid(clipped,[w,h],counters=counters)
    if logical!=[w,h]:order.append('single_pixel_center_bilinear_restoration')
    fields={'sensor_saturation':restore_grid(saturation,[w,h])}
    if policy is not None:fields['sensor_effective_sampling']=np.full((h,w),min(logical[0]/w,logical[1]/h),np.float32)
    receipt={'schema_version':'logical_sensor_v1','policy':policy,'seed':seed,'frame':'CAMERA_RASTER_PX',
        'logical_sensor_size':logical,'stored_raster_size':[w,h],'source_geometry_change':'NONE_SAME_GRID_RESTORE',
        'axis_sample_ratios':[logical[0]/w,logical[1]/h],'processing_order':order,'roles':sensor_roles(policy),
        'logical_saturated_pixels':int(saturation.sum()),'logical_saturated_fraction':float(saturation.mean()),
        'noise_model':'independent_gaussian_read_plus_signal_sqrt_gaussian_shot_approximation',
        'jpeg_on_logical_grid':quality is not None,'visible_glyph_ink':'NOT_COMPUTED'}
    count(counters,'sensor_evaluations')
    return linear_rgb(result,bound=1.),fields,receipt
