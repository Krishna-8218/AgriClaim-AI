"""Server-side PDF report generation for saved AgriClaim AI farmer assessments."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image

MANDATORY_DISCLAIMER = (
    "This report contains preliminary AI-generated crop-condition assessments based on uploaded "
    "photographs. It is not a verified agricultural diagnosis, physical farm inspection, insurance "
    "eligibility determination, or guarantee of crop loss or compensation. Consult a qualified "
    "agricultural expert for further evaluation."
)


def _safe_text(val: Any) -> str:
    """Normalize text for built-in PDF Helvetica encoding without losing readable symbols."""
    if val is None:
        return "-"
    s = str(val)
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u00b1": "+/-",
        "\u2022": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00b7": "|",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    return s.encode("latin-1", "replace").decode("latin-1")


def _fmt_label(val: Any) -> str:
    if not val:
        return "-"
    return str(val).replace("__", " - ").replace("_", " ").title()


def _fmt_pct(prob: Any) -> str:
    if prob is None:
        return "-"
    try:
        return f"{float(prob) * 100:.1f}%"
    except (TypeError, ValueError):
        return "-"


def _prepare_jpeg_stream(image_bytes: bytes | None) -> io.BytesIO | None:
    if not image_bytes:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((960, 720))
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88)
            buf.seek(0)
            return buf
    except Exception:
        return None


class _ReportPDF(FPDF):
    def header(self) -> None:
        self.set_fill_color(31, 122, 76)  # #1F7A4C botanical green
        self.rect(0, 0, 210, 22, style="F")
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 15)
        self.set_xy(14, 5.5)
        self.cell(182, 6, "AgriClaim AI", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Helvetica", "", 9)
        self.set_x(14)
        self.cell(182, 5, "Preliminary Crop-Condition Assessment Report", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(17, 24, 39)
        self.set_xy(14, 28)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_x(14)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(100, 116, 139)
        self.cell(182, 6, f"AgriClaim AI | Preliminary Farmer Report | Page {self.page_no()}", align="C")


def build_assessment_pdf(
    assessment: dict[str, Any],
    farmer_name: str,
    image_bytes: bytes | None = None,
) -> bytes:
    """Generate a PDF summary from saved Supabase assessment fields (without re-running models)."""
    pdf = _ReportPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(left=14, top=28, right=14)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()
    content_w = 182.0  # A4 210mm - 14mm left - 14mm right

    assessment_id = str(assessment.get("id") or "-")
    created_at_raw = str(assessment.get("created_at") or "-")
    try:
        dt = datetime.fromisoformat(created_at_raw.replace("Z", "+00:00"))
        created_fmt = dt.strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        created_fmt = created_at_raw

    crop_ctx = _fmt_label(assessment.get("crop_name"))
    overall_st = str(assessment.get("assessment_status") or "-")
    ma = assessment.get("model_a_result")
    mb = assessment.get("model_b_result")
    mc = assessment.get("model_c_result")

    # Metadata summary box
    pdf.set_fill_color(244, 246, 245)
    pdf.set_draw_color(220, 228, 223)
    y0 = pdf.get_y()
    pdf.rect(14, y0, content_w, 26, style="DF")
    pdf.set_xy(18, y0 + 3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(88, 5, _safe_text(f"Farmer: {farmer_name}"))
    pdf.cell(86, 5, _safe_text(f"Date: {created_fmt}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(18)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(88, 5, _safe_text(f"Assessment ID: {assessment_id}"))
    pdf.cell(86, 5, _safe_text(f"Status: {overall_st}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(18)
    pdf.cell(88, 5, _safe_text(f"Crop Context: {crop_ctx}"))
    img_key_short = str(assessment.get("image_path") or "-")
    if len(img_key_short) > 42:
        img_key_short = "..." + img_key_short[-39:]
    pdf.cell(86, 5, _safe_text(f"Private Key: {img_key_short}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_xy(14, y0 + 30)

    # Embedded original crop photograph
    img_stream = _prepare_jpeg_stream(image_bytes)
    if img_stream is not None:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(31, 122, 76)
        pdf.cell(content_w, 7, "Submitted Crop Photograph", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(17, 24, 39)
        img_y = pdf.get_y()
        pdf.image(img_stream, x=14, y=img_y, h=50)
        pdf.set_xy(14, img_y + 54)
    else:
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(content_w, 6, "Original crop image could not be embedded from private storage.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(17, 24, 39)

    def _section_heading(title: str) -> None:
        pdf.ln(2)
        pdf.set_x(14)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(31, 122, 76)
        pdf.cell(content_w, 7, _safe_text(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_draw_color(203, 228, 213)
        pdf.line(14, pdf.get_y(), 196, pdf.get_y())
        pdf.ln(2)
        pdf.set_x(14)
        pdf.set_text_color(17, 24, 39)
        pdf.set_font("Helvetica", "", 9.5)

    def _write_block(text: str, line_h: float = 5.0) -> None:
        pdf.set_x(14)
        pdf.multi_cell(content_w, line_h, _safe_text(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Model A
    _section_heading("Model A - Crop Disease & Insect-Pest Classification")
    if ma:
        _write_block(
            f"Predicted Crop: {_fmt_label(ma.get('predicted_crop'))} (Confidence: {_fmt_pct(ma.get('predicted_crop_confidence'))})\n"
            f"Declared Crop: {_fmt_label(ma.get('declared_crop'))} | Conditioning Used: {_fmt_label(ma.get('conditioning_crop_used'))} | Crop Disagreement: {bool(ma.get('crop_disagreement'))}\n"
            f"Predicted Condition: {_fmt_label(ma.get('predicted_condition'))} (Confidence: {_fmt_pct(ma.get('confidence'))})\n"
            f"Category: {_fmt_label(ma.get('category'))} | Agent: {ma.get('pathogen_or_agent', 'None')}"
        )
        for w in ma.get("warnings") or []:
            pdf.set_text_color(146, 64, 14)
            _write_block(f"Warning: {w}", line_h=4.5)
        pdf.set_text_color(17, 24, 39)
    else:
        _write_block("Model A results were not recorded for this assessment.")

    # Model B
    _section_heading("Model B - Crop Damage & Visual Extent Estimation")
    if mb:
        _write_block(
            f"Predicted Damage Category: {mb.get('damage_label', '-')} ({mb.get('predicted_class', '-')}) | Confidence: {_fmt_pct(mb.get('confidence'))}\n"
            f"Estimated Visual Extent: {mb.get('estimated_extent_pct', '-')}% (Rounded Decile: {mb.get('rounded_decile_extent_pct', '-')}% | Tier: {_fmt_label(mb.get('extent_severity_tier'))})"
        )
        for w in mb.get("warnings") or []:
            pdf.set_text_color(146, 64, 14)
            _write_block(f"Warning: {w}", line_h=4.5)
        if mb.get("unsupported_classes_notice"):
            pdf.set_text_color(71, 85, 105)
            _write_block(f"Notice: {mb['unsupported_classes_notice']}", line_h=4.5)
        pdf.set_text_color(17, 24, 39)
    else:
        _write_block("Model B results were not recorded for this assessment.")

    # Model C
    _section_heading("Model C - Growth Stage, Drought & Disturbance Signals")
    if mc:
        gs = mc.get("growth_stage") or {}
        dr = mc.get("drought") or {}
        dist = mc.get("disturbances") or {}
        sev_str = (
            f"{dr.get('estimated_drought_extent_pct')}% ({dr.get('rounded_decile_extent_pct')}% decile)"
            if dr.get("severity_applicable") and dr.get("estimated_drought_extent_pct") is not None
            else "Not applicable (drought probability < 50%)"
        )
        _write_block(
            f"Growth Stage: {gs.get('label', '-')} ({gs.get('predicted_code', '-')}) | Confidence: {_fmt_pct(gs.get('confidence'))}\n"
            f"Drought Detection: {'Detected' if dr.get('predicted_drought') else 'Below Threshold'} | Probability: {_fmt_pct(dr.get('probability'))} | Conditional Severity: {sev_str}"
        )
        details = dist.get("details") or []
        if details:
            scores_line = " | ".join(
                f"{d.get('label')}: {_fmt_pct(d.get('confidence'))} ({'Active' if d.get('predicted') else 'Low'})"
                for d in details
            )
            _write_block(f"Disturbances: {scores_line}")
        for w in mc.get("warnings") or []:
            pdf.set_text_color(146, 64, 14)
            _write_block(f"Warning: {w}", line_h=4.5)
        if mc.get("unsupported_domain_notice"):
            pdf.set_text_color(71, 85, 105)
            _write_block(f"Domain Notice: {mc['unsupported_domain_notice']}", line_h=4.5)
        pdf.set_text_color(17, 24, 39)
    else:
        _write_block("Model C results were not recorded for this assessment.")

    # Mandatory Disclaimer Box
    pdf.ln(4)
    pdf.set_x(14)
    pdf.set_fill_color(254, 243, 199)
    pdf.set_draw_color(245, 158, 11)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(120, 53, 15)
    pdf.multi_cell(
        content_w,
        5,
        _safe_text("IMPORTANT PRELIMINARY ASSESSMENT DISCLAIMER"),
        border=1,
        fill=True,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.set_x(14)
    pdf.set_font("Helvetica", "", 8.8)
    pdf.multi_cell(
        content_w,
        4.6,
        _safe_text(MANDATORY_DISCLAIMER),
        border=1,
        fill=True,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    return bytes(pdf.output())
