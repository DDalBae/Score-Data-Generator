"""Independent worker-owned Verovio rendering and in-process rasterization."""

from __future__ import annotations

import os
import io
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .active_finalize import finalize_svg
from .validation_context import FinalizedPageContext

ADDITIONAL_ATTRIBUTES = (
    "note@pname", "note@oct", "note@dur", "note@dots", "note@accid",
    "rest@dur", "rest@dots", "mRest@dur", "mRest@dots", "chord@dur",
    "chord@dots", "staff@n", "layer@n", "measure@n", "clef@shape",
    "clef@line", "keySig@sig", "meterSig@count", "meterSig@unit",
)


@dataclass(frozen=True)
class ActiveRenderedPage:
    page_no: int
    raw_svg: Path
    final_svg: Path
    png: Path
    index: Any
    raster_evidence: dict[str, object] | None = None
    finalized_context: FinalizedPageContext | None = None


@dataclass(frozen=True)
class ActiveRenderResult:
    pages: tuple[ActiveRenderedPage, ...]
    timing: dict[str, float]
    effective_options: dict[str, object]
    provider_audit: dict[str, object]
    performed_pitch: dict[str, object] | None = None
    text_audit: dict[str, object] | None = None


def active_render_options() -> dict[str, object]:
    """Locked case options independently expressed in the active wrapper."""
    return {
        "inputFrom": "mei", "pageWidth": 2100, "pageHeight": 2970,
        "pageMarginTop": 80, "pageMarginBottom": 80,
        "pageMarginLeft": 80, "pageMarginRight": 80, "scale": 40,
        "unit": 9.0, "svgViewBox": True, "svgHtml5": True,
        "svgBoundingBoxes": True, "svgContentBoundingBoxes": True,
        "font": "Gootville", "fontFallback": "Leipzig",
        "svgAdditionalAttribute": list(ADDITIONAL_ATTRIBUTES),
        "breaks": "encoded", "condense": "none", "lyricWordSpace": 1.2,
        "lyricHeightFactor": 1.0, "lyricTopMinMargin": 2.0,
        "extenderLineMinSpace": 1.5,
    }


def _page_limit(graph, engraving, selected_font):
    """Keep legacy provider bounds; validate the explicit long document arm."""
    from score_data_generator.notation.document_context import DocumentContext, LONG_POLICY, page_measures
    context = engraving.get("page_layout", {}).get("document_context")
    if selected_font is not None and type(context) is dict and context.get("policy_id") == LONG_POLICY:
        declared = DocumentContext.from_mapping(context)
        if declared.measure_count != len(graph["measures"]):
            raise ValueError("DOCUMENT_CONTEXT_SOURCE_PAGE_BOUND")
        page_measures(engraving, 1)
        return 16
    return 4 if graph.get("score_kind") == "grouped_score" else 3 if selected_font is not None else 8


class ActiveRenderer:
    """One toolkit belongs to one process and is never shared concurrently."""

    def __init__(self, resource_root: Path, *, expected_resource_rows=None,
                 expected_membership_sha256: str | None = None):
        self.resource_root = Path(resource_root).resolve(strict=True)
        self.resource_reader = None
        if expected_resource_rows is not None:
            from score_data_generator.resources.verified_read import VerifiedResourceReader

            self.resource_reader = VerifiedResourceReader(self.resource_root, expected_resource_rows,
                                                          expected_membership_sha256)
        elif expected_membership_sha256 is not None:
            raise ValueError("EXPECTED_RESOURCE_MEMBERSHIP_ROWS_REQUIRED")
        # No native resource loading occurs until the complete supplied
        # expected membership is verified and snapshotted. The optional None
        # route preserves the separately verified historical caller contract.
        import verovio

        self._owner = os.getpid()
        self._lock = threading.Lock()
        self._toolkit = verovio.toolkit()
        self._toolkit.setResourcePath(str(self.resource_root))
        self.completed_scores = 0
        # Private execution diagnostic counter, not an accepted payload field.
        # Font qualification happens before loadData and therefore counts zero.
        self.native_load_calls = 0
        self.invalid = False
        from .font_audit import FontUseAuditor

        self._font_auditor = FontUseAuditor(self.resource_root, reader=self.resource_reader)
        self._text_outliner = None

    @property
    def text_outliner(self):
        """Shared immutable face/glyph context for quality re-evaluation."""
        return self._text_outliner

    def render(self, mei_bytes: bytes, graph: Any, engraving: Any,
               output_root: Path, *, selected_font: str | None = None, retained_pages=None) -> ActiveRenderResult:
        if os.getpid() != self._owner or self.invalid:
            raise RuntimeError("renderer context is invalid or belongs to another process")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("renderer context cannot be shared concurrently")
        try:
            return self._render(mei_bytes, graph, engraving, Path(output_root), selected_font, retained_pages)
        except BaseException as exc:
            from .layout_capacity import PageCapacityRejected
            from score_data_generator.core.page_fit import selected
            if type(exc) is PageCapacityRejected and selected(engraving):
                # Finalizer rejected geometry after a successful native render.
                # Next declared attempt resets all native options and data.
                raise
            self.invalid = True
            raise
        finally:
            self._lock.release()

    def _render(self, mei_bytes: bytes, graph: Any, engraving: Any,
                output_root: Path, selected_font: str | None, retained_pages=None) -> ActiveRenderResult:
        from .svg_index import SvgIndex

        started = time.perf_counter()
        options = active_render_options()
        engraving_mapping = engraving.as_mapping() if hasattr(engraving, "as_mapping") else engraving
        graph_mapping = graph.as_mapping() if hasattr(graph, "as_mapping") else graph
        if retained_pages is not None:
            from score_data_generator.execution.retained_print import RetainedPrintPages
            if selected_font is None or type(retained_pages) is not RetainedPrintPages:
                raise ValueError('RETAINED_PRINT_EXPLICIT_GENERAL_INPUT_REQUIRED')
            retained_pages.verify_inputs(graph_mapping,engraving_mapping,mei_bytes)
        page_limit = _page_limit(graph_mapping, engraving_mapping, selected_font)
        qualification = None
        text_qualification = None
        if selected_font is not None:
            from score_data_generator.core.score import Score
            from .general_options import general_options
            from .font_qualification import qualify_score_font

            if engraving_mapping.get("font_id") != selected_font:
                raise ValueError("ENGRAVING_SELECTED_FONT_MISMATCH")
            if not isinstance(graph, Score):
                graph = Score.from_mapping(graph_mapping)
            features = graph.profile
            from score_data_generator.core.tablature import is_tab_view
            from score_data_generator.notation.tab_controls import event_binding
            options = general_options(engraving_mapping, selected_font,
                tab_event_anchors=any(event_binding(graph_mapping, control) is not None
                    for control in graph_mapping.get('notation_controls', ())),
                percussion_techniques=graph_mapping.get('percussion_technique_plan') is not None,
                harmonics=bool(getattr(getattr(graph.musical,"instrument_techniques",None),"harmonics",())),
                notation_occurrences=graph.musical_notation is not None
                    and (graph.musical_notation.occurrence_plan is not None or graph.musical_notation.symbol_plan is not None),
                percussion=features.is_percussion or any(s.get("sound_kind") == "unpitched" for s in graph_mapping["staves"]),
                grouped=features.is_grouped, musical=features.is_musical,
                musical_notation=features.is_musical and graph.musical.notation is not None,
                common_pitched_notation=graph.musical_notation is not None
                    and graph.musical_notation.policy_id == "common-pitched-notation-v1", tablature=is_tab_view(graph),
                repedal=getattr(graph.musical,"pedal_timeline",None) is not None,
                time_controls=graph.time_controls,
                expression_plan=graph.musical_notation is not None
                    and graph.musical_notation.expression_plan is not None,
                beat_repeat_chain=graph_mapping.get("beat_repeats", {}).get("policy", {}).get("policy_id")
                    == "previous-beat-repeat-v2",
                rhythm_slash=any(event.kind == "rhythm" for event in graph.events),
                piano_hands=graph_mapping.get('piano_hand_plan') is not None,
                fingering_plan=graph_mapping.get('fingering_plan') is not None,
                cue_overlay=(graph_mapping.get('view_projection') or {}).get('cue_overlay'),
                ensemble_display=(graph_mapping.get('view_projection') or {}).get('kind')=='ensemble_display')
            if engraving_mapping.get("font_family") != options["font"]:
                raise ValueError("ENGRAVING_SELECTED_FONT_FAMILY_MISMATCH")
            qualification = qualify_score_font(self.resource_root, graph_mapping, selected_font,
                                               reader=self.resource_reader, engraving=engraving_mapping)
            from .text_outline import TextOutliner

            if self._text_outliner is None:
                self._text_outliner = TextOutliner(self.resource_root, reader=self.resource_reader)
            text_qualification = self._text_outliner.qualify(graph_mapping,
                engraving_mapping.get("page_layout"))
        justification = engraving_mapping.get("last_system_justification", "default_ragged")
        if justification == "force_full_width":
            options["minLastJustification"] = 0.0
        elif justification != "default_ragged":
            raise ValueError("UNSUPPORTED_LAST_SYSTEM_JUSTIFICATION")
        # Reset every option, then loadData replaces the previous document.
        self._toolkit.resetOptions()
        # Never use zero: Verovio interprets it as a time-derived random seed.
        self._toolkit.resetXmlIdSeed(int(graph_mapping["seed"]) % 2147483646 + 1)
        if self._toolkit.setOptions(options) is False:
            raise RuntimeError("Verovio rejected active options")
        if selected_font is not None or self._text_outliner is not None:
            # Pinned 6.2.1 toolkit.cpp:1194 tests a JSON String before applying
            # this Boolean option to Resources. Its OptionBool parser accepts
            # these strings; querying the effective Boolean remains required.
            # Reset false also prevents general -> compatibility context leaks.
            if self._toolkit.setOptions({"fontTextLiberation": "true" if selected_font is not None else "false"}) is False:
                raise RuntimeError("Verovio rejected pinned text-resource activation")
        effective = self._toolkit.getOptions() if selected_font is not None else options
        if selected_font is not None and any(effective.get(key) != options[key]
                                              for key in ("font", "fontFallback", "fontTextLiberation")):
            raise RuntimeError("EFFECTIVE_FONT_CONFIGURATION_MISMATCH")
        if "native_layout" in engraving_mapping and any(effective.get(key) != value
                for key, value in engraving_mapping["native_layout"]["native_options"].items()):
            raise RuntimeError("EFFECTIVE_LAYOUT_CONFIGURATION_MISMATCH")
        if "page_layout" in engraving_mapping:
            from .general_options import resolved_page_options
            if any(effective.get(k) != v for k, v in resolved_page_options(engraving_mapping).items()):
                raise RuntimeError("EFFECTIVE_PAGE_LAYOUT_CONFIGURATION_MISMATCH")
        mei = ET.fromstring(mei_bytes)
        self.native_load_calls += 1
        if self._toolkit.loadData(mei_bytes.decode("utf-8-sig")) is False:
            raise RuntimeError("Verovio rejected active MEI")
        count = int(self._toolkit.getPageCount())
        if not 1 <= count <= page_limit:
            raise RuntimeError(f"active page count exceeds bounded profile: {count}")
        if retained_pages is not None and len(retained_pages.pages)!=count:
            raise ValueError('RETAINED_PRINT_NATIVE_PAGE_COUNT_MISMATCH')
        import resvg_py
        from PIL import Image

        pages = []
        raster_ms = 0.0
        canonical_ms = 0.0
        font_audits = []
        text_audits = []
        for number in range(1, count + 1):
            saved = None if retained_pages is None else retained_pages.pages[number-1]
            raw_text = str(self._toolkit.renderToSVG(number)) if saved is None else saved[0].decode('utf8')
            raw = output_root / "render" / f"page_{number:03d}.raw.svg"
            final = output_root / "render" / f"page_{number:03d}.svg"
            png = output_root / "raster" / f"page_{number:03d}.png"
            raw.parent.mkdir(parents=True, exist_ok=True)
            png.parent.mkdir(parents=True, exist_ok=True)
            if saved is None:
                raw.write_text(raw_text, encoding="utf-8")
            else:
                with raw.open('xb') as stream:stream.write(saved[0])
            raw_bytes = raw.read_bytes()
            if selected_font is None:
                final_bytes = finalize_svg(raw_text, mei, number)
            else:
                from .general_finalize import finalize_general_svg

                final_bytes = finalize_general_svg(raw_bytes.decode("utf-8"), self._text_outliner, text_qualification,
                    score=graph, engraving=engraving_mapping)
            if saved is not None and final_bytes!=saved[1]:
                raise ValueError('RETAINED_PRINT_CURRENT_FINALIZATION_MISMATCH')
            final.write_bytes(final_bytes)
            raster_started = time.perf_counter()
            raster_evidence = None
            if selected_font is None:
                # The immutable migration raster path is unchanged.
                raster_payload = resvg_py.svg_to_bytes(
                    svg_path=str(final), background="#ffffff", dpi=180,
                    resources_dir=str(final.parent),
                )
                with Image.open(io.BytesIO(raster_payload)) as raster_image:
                    raster_image.convert("RGB").save(png, format="PNG")
            else:
                from .raster import rasterize_general

                png_payload, raster_evidence = rasterize_general(final_bytes)
                if saved is not None and png_payload!=saved[2]:
                    raise ValueError('RETAINED_PRINT_CURRENT_RASTER_MISMATCH')
                png.write_bytes(png_payload)
            raster_ms += (time.perf_counter() - raster_started) * 1000
            parse_started = time.perf_counter()
            if raster_evidence is None:
                with Image.open(png) as image:
                    dimensions = image.size
            else:
                dimensions = tuple(raster_evidence["raster_size"])
            index = SvgIndex(final_bytes, dimensions)
            if selected_font is None:
                font_audits.append(self._font_auditor.audit(index))
            else:
                font_audits.append(self._font_auditor.audit_selected(index, selected_font, effective,
                    score=graph,engraving=engraving_mapping,page_no=number))
                text_audits.append(self._text_outliner.audit(index))
            canonical_ms += (time.perf_counter() - parse_started) * 1000
            finalized_context = None if selected_font is None else FinalizedPageContext.capture(
                raw=raw_bytes, final=final_bytes, score=graph, engraving=engraving_mapping,
                text_qualification=text_qualification, raster_evidence=raster_evidence, index=index)
            pages.append(ActiveRenderedPage(number, raw, final, png, index, raster_evidence, finalized_context))
        performed_pitch = None
        if selected_font is not None:
            from .performed_pitch import audit_performed_pitch
            if graph.temporal_domain is not None:
                # The irregular MEI windows are print carriers. Their native
                # MIDI is not an authority for independently anchored clocks.
                performed_pitch = {"status": "NOT_COMPUTED", "scope": "native_print_carrier_MIDI",
                    "reason": "explicit temporal source requires its independent performance realization"}
            elif any(event.kind == "rhythm" for event in graph.events):
                from score_data_generator.notation.rhythm_slash import native_performance_not_computed
                performed_pitch = native_performance_not_computed()
            elif features.is_grouped:
                from .performance_grouped import audit_grouped_native_performance
                def counted_projection_load(data):
                    self.native_load_calls += 1
                    return self._toolkit.loadData(data)
                performed_pitch = audit_grouped_native_performance(self._toolkit, graph_mapping, engraving_mapping,
                    load_data=counted_projection_load)
            elif features.is_percussion:
                from score_data_generator.core.percussion import performance_not_computed
                performed_pitch = performance_not_computed(graph)
            elif features.expanded_notation:
                from .performance_v2 import audit_score_performance
                performed_pitch = audit_score_performance(self._toolkit, graph_mapping, engraving_mapping)
            else:
                performed_pitch = audit_performed_pitch(self._toolkit, graph_mapping)
        self.completed_scores += 1
        total_ms = (time.perf_counter() - started) * 1000
        unique_fingerprints = {
            (glyph["codepoint"], glyph["sha256"])
            for audit in font_audits for glyph in audit["fingerprints"]
        }
        audit_result = {"pages": font_audits, "all_primary_only": True,
                       "unique_glyph_fingerprint_count": len(unique_fingerprints),
                       "referenced_use_count": sum(int(row["referenced_use_count"]) for row in font_audits),
                       "primary_use_count": sum(int(row["primary_use_count"]) for row in font_audits),
                       "provider_use_count": 0, "non_provider_use_count": 0,
                       "undeclared_use_count": 0, "ambiguous_use_count": 0}
        if qualification is not None:
            required = set(qualification["requirements"]["music_glyphs"])
            actual = {codepoint for codepoint, _ in unique_fingerprints}
            if actual - required:
                raise ValueError(f"UNPLANNED_ACTUAL_MUSIC_GLYPHS:{sorted(actual - required)}")
            qualification["disposition"] = "RESOURCE_AND_ACTUAL_USE_QUALIFIED"
            qualification["actual_used_glyphs"] = sorted(actual)
            audit_result["qualification"] = qualification
            audit_result["selected_font_id"] = selected_font
            audit_result["shared_outline_use_count"] = sum(row["shared_outline_use_count"] for row in font_audits)
        text_audit = None if text_qualification is None else {
            "qualification": text_qualification, "pages": text_audits,
            "disposition": "RESOURCE_AND_ACTUAL_USE_QUALIFIED", "system_font_access": "FORBIDDEN",
            "glyph_count": sum(row["glyph_count"] for row in text_audits), "fallback_count": 0}
        return ActiveRenderResult(tuple(pages), {
            "render_ms": total_ms - raster_ms - canonical_ms,
            "raster_ms": raster_ms, "canonical_ms": canonical_ms,
        }, options, audit_result, performed_pitch, text_audit)
