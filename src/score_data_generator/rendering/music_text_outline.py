"""Actual native metronome WOFF2 glyphs, with bound contours and metrics.

Native <symbol> emits a music-font tspan. Its existing bundled WOFF2 outline
is distinct from the SVG symbol inventory and is qualified as such. No font
substitution or invisible surrogate note is involved.
"""
import base64
import hashlib
import io
import re
from xml.etree import ElementTree as ET

SVG = "{http://www.w3.org/2000/svg}"


class MusicTextOutliner:
    def __init__(self, root, reader):
        self.root, self.reader = root, reader
        self.faces = {}
        self.fonts = {}

    def face(self, family, codepoint="ECA5"):
        from score_data_generator.core.metronome import GLYPH_CLASSES
        from score_data_generator.notation.registry import CONTROL_SPECS
        occurrence_glyphs = {glyph for spec in CONTROL_SPECS.values() if spec.kind in {'dynamic', 'articulation'}
            for glyph in spec.glyphs()}
        if family not in {"Bravura", "Leland", "Gootville"}:
            raise ValueError("UNQUALIFIED_MUSIC_TEXT_FAMILY")
        if codepoint not in GLYPH_CLASSES and codepoint not in occurrence_glyphs and codepoint not in {"E0D9","E0DB","E0DD"}:
            raise ValueError("UNQUALIFIED_METRONOME_CODEPOINT")
        if (family, codepoint) not in self.faces:
            from fontTools.ttLib import TTFont
            from fontTools.pens.svgPathPen import SVGPathPen
            if family not in self.fonts:
                relative = family + ".css"
                payload = self.reader.read(relative) if self.reader else (self.root / relative).read_bytes()
                text = payload.decode("utf-8").replace("\r\n", "\n").strip()
                matches = re.findall(r"base64,([A-Za-z0-9+/=\s]+)\)", text)
                if len(matches) != 1:
                    raise ValueError("UNSUPPORTED_MUSIC_TEXT_CSS")
                font_data = base64.b64decode(re.sub(r"\s", "", matches[0]), validate=True)
                self.fonts[family] = (TTFont(io.BytesIO(font_data), lazy=False), text,
                    hashlib.sha256(payload).hexdigest(), hashlib.sha256(font_data).hexdigest())
            font, text, css_digest, font_digest = self.fonts[family]
            name = font.getBestCmap().get(int(codepoint, 16))
            if name is None:
                raise ValueError("REQUIRED_METRONOME_WOFF_GLYPH_MISSING")
            pen = SVGPathPen(font.getGlyphSet())
            font.getGlyphSet()[name].draw(pen)
            path = pen.getCommands()
            self.faces[(family, codepoint)] = {"css": text, "css_sha256": css_digest,
                "font_sha256": font_digest, "path": path,
                "glyph_sha256": hashlib.sha256(path.encode()).hexdigest(), "units": font["head"].unitsPerEm,
                "advance": font["hmtx"].metrics[name][0]}
        return self.faces[(family, codepoint)]

    def accept_css(self, content):
        family = re.search(r"font-family:\s*['\"]([^'\"]+)['\"]", content)
        if family is None or content.replace("\r\n", "\n").strip() != self.face(family[1])["css"]:
            raise ValueError("UNBOUND_EMBEDDED_MUSIC_TEXT_CSS")

    def split_native_text(self, root, outliner, qualification):
        from .text_outline import _style, _number
        from score_data_generator.notation.document_presentation import BAR_TEMPO_POLICY
        parents = {c: n for n in root.iter() for c in n}
        allowed = {c["control_id"]: c for c in qualification.get("music_symbols", ())}
        notation = {c['control_id']: c for c in qualification.get('notation_symbols', ())}
        for text in tuple(root.iter(SVG + "text")):
            symbols = [n for n in text.iter() if n.get("class") == "symbol"]
            ancestors, cursor = [], text
            while cursor is not None:
                ancestors.append(cursor)
                cursor = parents.get(cursor)
            tempo = next((n for n in ancestors if n.get("class") == "tempo"), None)
            control_id = tempo.get("data-id", tempo.get("id")) if tempo is not None else None
            dynam = next((n for n in ancestors if n.get('class') == 'dynam'), None)
            if dynam is None:
                dynam = next((n for n in ancestors if 'dir' in n.get('class', '').split()
                    and n.get('data-type', '').startswith('tab-point-articulation-v1-')), None)
            notation_id = dynam.get('data-id', dynam.get('id')) if dynam is not None else None
            selected_notation = notation_id in notation
            if not symbols and not selected_notation:
                continue
            if selected_notation:
                control_id = notation_id
                expected = notation[control_id]['codepoints']
            else:
                expected = allowed.get(control_id, {}).get("codepoints", [allowed.get(control_id, {}).get("codepoint")])
            if not selected_notation and (control_id not in allowed or [s.get("data-glyph.num") for s in symbols] != ["U+" + cp for cp in expected]):
                raise ValueError("UNPLANNED_NATIVE_MUSIC_TEXT_SYMBOL")
            style = {"font-size": "0", "font-weight": "normal", "font-style": "normal", "font-family": "Liberation"}
            for node in reversed(ancestors):
                style = _style(node, style)
            runs = []
            def collect(node, inherited):
                actual = _style(node, inherited)
                if selected_notation and 'letter-spacing' in node.attrib:
                    actual['letter-spacing'] = node.get('letter-spacing')
                if node is not text and any(k in node.attrib for k in ("x", "y", "dx", "dy", "rotate", "transform")):
                    raise ValueError("UNSUPPORTED_POSITIONED_MUSIC_TEXT")
                if node.text and node.text.strip():
                    runs.append((node.text.replace("\u00a0", " "), actual))
                for child in node:
                    if child.tag != SVG + "tspan":
                        raise ValueError("UNSUPPORTED_MIXED_MUSIC_TEXT_CHILD")
                    collect(child, actual)
                    if child.tail and child.tail.strip():
                        runs.append((child.tail.replace("\u00a0", " "), actual))
            collect(text, style)
            x, y = _number(text.get("x", "0")), _number(text.get("y", "0"))
            anchor = text.get('text-anchor', 'start')
            if anchor not in ({'start', 'middle', 'end'} if selected_notation else {'start'}) or any(k in text.attrib for k in ("dx", "dy", "rotate", "transform")):
                raise ValueError("UNSUPPORTED_MIXED_TEXT_ANCHOR")
            if selected_notation:
                width = 0
                for value, actual in runs:
                    size = _number(actual['font-size'])
                    spacing = _number(actual.get('letter-spacing', '0'))
                    family = actual['font-family'].strip("\"'")
                    if value and all(f'{ord(c):04X}' in expected for c in value):
                        width += sum(self.face(family, f'{ord(c):04X}')['advance'] * size /
                            self.face(family, f'{ord(c):04X}')['units'] + spacing for c in value)
                    else:
                        if any(ord(c) > 126 for c in value) or family not in {'Liberation', 'Liberation, serif'} or spacing:
                            raise ValueError('UNQUALIFIED_NOTATION_LATIN_RUN')
                        face_id = actual['font-weight'] + '-' + actual['font-style']
                        width += sum(outliner._glyph(face_id, ord(c))[1] for c in value) * size / outliner.faces[face_id]['units']
                x -= width * {'start': 0, 'middle': 0.5, 'end': 1}[anchor]
            owner_key = 'data-notation-control' if selected_notation else 'data-time-control'
            group = ET.Element(SVG + "g", {"class": 'omr-mixed-notation-text' if selected_notation else "omr-mixed-tempo-text", owner_key: control_id})
            glyph_codepoints = []
            shared_contact = (qualification.get("tempo_presentation", {}).get("policy_id")
                == BAR_TEMPO_POLICY and len(expected) > 1)
            music_run = None
            for value, actual in runs:
                size = _number(actual["font-size"])
                if value and all(f"{ord(c):04X}" in expected for c in value):
                    family = actual["font-family"].strip("\"'")
                    for char in value:
                        cp = f"{ord(char):04X}"
                        face = self.face(family, cp)
                        scale = size / face["units"]
                        destination = group
                        transform = f"translate({x:.12g},{y:.12g}) scale({scale:.12g},{-scale:.12g})"
                        if shared_contact:
                            key = (family, size, face["units"])
                            if music_run is None or music_run[0] != key:
                                destination = ET.SubElement(group, SVG + "g", {
                                    "class": "omr-mixed-tempo-text", "data-time-control": control_id,
                                    "transform": transform})
                                music_run = [key, destination, 0]
                            destination = music_run[1]
                            # Consecutive glyphs share the same font-unit frame.
                            # A preceding xmax equal to its hmtx advance and the
                            # next origin now use the identical affine operation;
                            # separate rounded absolute translations did not.
                            transform = f"translate({music_run[2]:.12g},0)"
                            music_run[2] += face["advance"]
                        ET.SubElement(destination, SVG + "path", {"d": face["path"], "stroke": "none", "fill": "black",
                            "transform": transform,
                            "data-music-codepoint": cp, "data-music-family": family,
                            "data-music-css-sha256": face["css_sha256"], "data-music-font-sha256": face["font_sha256"],
                            "data-music-glyph-sha256": face["glyph_sha256"], owner_key: control_id})
                        x += face["advance"] * scale + (_number(actual.get('letter-spacing', '0')) if selected_notation else 0)
                        glyph_codepoints.append(cp)
                else:
                    music_run = None
                    if any(ord(c) > 126 for c in value) or actual["font-family"].strip("\"'") not in {"Liberation", "Liberation, serif"}:
                        raise ValueError("UNQUALIFIED_MIXED_LATIN_TEXT")
                    child = ET.SubElement(group, SVG + "text", {"x": f"{x:.12g}", "y": f"{y:.12g}", **actual})
                    child.text = value
                    face_id = actual["font-weight"] + "-" + actual["font-style"]
                    x += sum(outliner._glyph(face_id, ord(c))[1] for c in value) * size / outliner.faces[face_id]["units"]
            if glyph_codepoints != expected:
                raise ValueError("ACTUAL_METRONOME_GLYPH_CARDINALITY")
            parent = parents[text]
            position = list(parent).index(text)
            parent.remove(text)
            parent.insert(position, group)

    def audit(self, index):
        result = []
        for node in index.elements:
            if not node.get("data-music-codepoint"):
                continue
            cp = node.get("data-music-codepoint")
            face = self.face(node.get("data-music-family"), cp)
            if (node.get("d") != face["path"]
                    or node.get("data-music-css-sha256") != face["css_sha256"]
                    or node.get("data-music-font-sha256") != face["font_sha256"]
                    or node.get("data-music-glyph-sha256") != face["glyph_sha256"]):
                raise ValueError("ACTUAL_METRONOME_WOFF_OUTLINE_MISMATCH")
            result.append({"codepoint": cp, "family": node.get("data-music-family"),
                "css_sha256": face["css_sha256"], "font_sha256": face["font_sha256"], "glyph_sha256": face["glyph_sha256"],
                "source_control_id": node.get("data-time-control", node.get('data-notation-control')), "provider": node.get("data-source-owned-provider", "actual_native_selected_bundled_woff2")})
        return result
