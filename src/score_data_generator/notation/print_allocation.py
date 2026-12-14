"""Portable physical-page marker independent of composition and rendering."""
from dataclasses import dataclass
from .document_context import LONG_POLICY, POLICIES as DOCUMENT_POLICIES

POLICY = "source-bound-print-allocation-v1"


@dataclass(frozen=True, slots=True)
class PrintAllocation:
    source_page_count: int
    print_page_count: int
    policy_id: str = POLICY

    def validate(self):
        if (self.policy_id not in (POLICY, *DOCUMENT_POLICIES) or any(type(v) is not int or not 1 <= v <= (16 if self.policy_id == LONG_POLICY else 6 if self.policy_id == 'bounded-document-context-v2' else 4)
                for v in (self.source_page_count, self.print_page_count))):
            raise ValueError("PRINT_ALLOCATION_MARKER_BOUND")
        if self.policy_id == 'bounded-document-context-v1' and (self.source_page_count != 1 or self.print_page_count > 3):
            raise ValueError('DOCUMENT_ALLOCATION_MARKER_BOUND')
        if self.policy_id in ('bounded-document-context-v2', LONG_POLICY) and self.source_page_count != 1:
            raise ValueError('DOCUMENT_ALLOCATION_MARKER_BOUND')

    def as_mapping(self):
        self.validate()
        return {"policy_id": self.policy_id, "source_page_count": self.source_page_count,
            "print_page_count": self.print_page_count}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {"policy_id", "source_page_count", "print_page_count"}:
            raise ValueError("PRINT_ALLOCATION_MARKER_FIELDS")
        result = cls(**value)
        result.validate()
        return result


def projected_print_counts(parents, max_image_pixels):
    """Exact clean-only physical expansion, shared by planner and consumer.

    Capture children are a separate operation over the published clean pages.
    This allocation cannot silently add another set of optical captures.
    """
    if (type(parents) is not list or not parents or type(max_image_pixels) is not int
            or max_image_pixels < 1):
        raise ValueError("PRINT_ALLOCATION_COUNT_INPUT")
    clean = full_pages = view_pages = fonts = views = 0
    for parent in parents:
        document_policy = parent.get('print_page_layout',{}).get('document_context',{}).get('policy_id')
        maximum = 16 if document_policy == LONG_POLICY else 6 if document_policy == 'bounded-document-context-v2' else 4
        if (type(parent) is not dict or parent.get("capture_specs") != []
                or type(parent.get("page_count")) is not int or not 1 <= parent["page_count"] <= maximum
                or type(parent.get("fonts")) is not list or not parent["fonts"]
                or any(type(f) is not str or not f for f in parent["fonts"])
                or len(set(parent["fonts"])) != len(parent["fonts"])
                or type(parent.get("score_views")) is not list):
            raise ValueError("PRINT_ALLOCATION_REQUIRES_CLEAN_MUSICAL_PARENTS")
        count = len(parent["fonts"])
        local_pages = parent["page_count"]
        full_pages += local_pages
        for view in parent["score_views"]:
            if (type(view) is not dict or type(view.get("page_count")) is not int
                    or not 1 <= view["page_count"] <= maximum):
                raise ValueError("PRINT_ALLOCATION_VIEW_COUNT")
            local_pages += view["page_count"]
        local_views = 1 + len(parent["score_views"])
        views += local_views
        fonts += count * local_views
        clean += count * local_pages
        view_pages += local_pages
    return {"composition_parents": len(parents), "composition_pages": full_pages,
        "font_render_variants": fonts, "clean_page_images": clean, "degraded_images": 0,
        "total_images": clean, "mandatory_staff_masks": 3 * clean,
        "appearance_support_maps_upper_bound": 0, "score_pixels_upper_bound": max_image_pixels * clean,
        "score_views": views, "part_views": views - len(parents), "view_pages": view_pages}


def projected_document_counts(parents, max_image_pixels):
    """New document selector retains only declared clean/neutral-flat expansion."""
    from copy import deepcopy
    from score_data_generator.optics.policy import appearance_roles
    clean_parents=deepcopy(parents)
    for parent in clean_parents:parent['capture_specs']=[]
    result=projected_print_counts(clean_parents,max_image_pixels)
    children=appearance=0
    for parent in parents:
        specs=parent.get('capture_specs')
        if type(specs) is not list or len(specs)>1:raise ValueError('DOCUMENT_CAPTURE_SCOPE')
        for spec in specs:
            if (spec.get('profile')!='single-page-optics-v1' or spec.get('preset')!='flat_page'
                    or spec.get('view')!='raw_camera' or spec.get('optics')!={
                        'policy_id':'single-page-optics-v1','appearance':{'droplets':None,'illumination':None,'sleeve':None},
                        'lens':None,'sensor':None}):
                raise ValueError('DOCUMENT_CAPTURE_NEUTRAL_REQUIRED')
            pages=sum(v['page_count'] for v in [parent,*parent['score_views']])*len(parent['fonts'])
            children+=pages
            appearance+=pages*(1+len(appearance_roles(spec['optics']['appearance'])))
    result['degraded_images']=children
    result['total_images']+=children
    result['mandatory_staff_masks']=3*result['total_images']
    result['appearance_support_maps_upper_bound']=appearance
    result['score_pixels_upper_bound']=max_image_pixels*result['total_images']
    return result
