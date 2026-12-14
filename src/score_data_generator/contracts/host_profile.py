"""Portable identity of the explicitly selected local ambient font pins."""
from .json_codec import canonical_sha256


CURRENT_LOCAL_HOST = 'windows-times-20261115'
BASE_TOOLCHAIN = 'c6bfd58ce874957d85dedb36a2bc52ba0bd173796bcd35696cfe1763b507d282'
TEXT_POLICY_DIGEST = '7b01194c12eea3bfc93d71629e4027b3a8066d7119a5d32a3f69c63254250fd0'
BUNDLED_TEXT_CSS_SHA256 = '4e1c34e8bcb383ad3539bfa65ec6b62b967c55fb79f1d494b5c1b35e9b1f96d3'
AMBIENT_PINS = (
    (r'C:\Windows\Fonts\times.ttf', 1190952, '0bf1b21b27b370039b60eca23d532c3fe3fb308750d8f13816db70a6cb666804'),
    (r'C:\Windows\Fonts\timesi.ttf', 963084, '11e6aae7436a5f2442eada66493d1767c78dde02acedc0afa6e7d0afeb0f3a14'),
)


def host_binding(profile_id, toolchain, text):
    if profile_id != CURRENT_LOCAL_HOST or toolchain != BASE_TOOLCHAIN or canonical_sha256(text) != TEXT_POLICY_DIGEST:
        raise ValueError('HOST_PROFILE_BASE_OR_TEXT_BINDING')
    return dict(profile_id=profile_id, base_toolchain_sha256=toolchain, text_policy_sha256=TEXT_POLICY_DIGEST,
        ambient_dependencies_sha256=canonical_sha256([list(pin) for pin in AMBIENT_PINS]))


def validate_resource_host(resources):
    if 'host_profile' not in resources:
        return None
    actual = resources['host_profile']
    if type(actual) is not dict or actual != host_binding(actual.get('profile_id'),
            resources.get('toolchain_lock_sha256'), resources.get('text_policy')):
        raise ValueError('HOST_PROFILE_RESOURCE_BINDING')
    return actual


def validate_host_runtime(resources, runtime):
    selected = validate_resource_host(resources)
    if selected is None and 'host_profile' not in runtime:
        return
    if (selected is None or runtime.get('host_profile') != selected or runtime.get('ambient_dependency_count') != 2
            or runtime.get('identity') != canonical_sha256({k:v for k,v in runtime.items() if k != 'identity'})):
        raise ValueError('HOST_PROFILE_RUNTIME_BINDING')
