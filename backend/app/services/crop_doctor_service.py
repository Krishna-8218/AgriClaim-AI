"""AI Crop Doctor & Personalized 7-Day Action Plan orchestrator."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from google import genai
from google.genai import types

from app.core.config import BackendSettings, get_settings
from app.schemas.crop_doctor import (
    ActionPlanPhase,
    AgriKnowledgeReference,
    CropDoctorConditionSection,
    CropDoctorDamageSection,
    CropDoctorModelAvailability,
    CropDoctorOverviewSection,
    CropDoctorProtectionSection,
    CropDoctorSourcesSection,
    CropDoctorStructuredReport,
    FollowUpComparisonSummary,
    FollowUpMetricDelta,
    PerModelConfidenceItem,
    SafeChemicalRecommendation,
)
from app.services.agri_knowledge_service import (
    AgriKnowledgeService,
    get_agri_knowledge_service,
)
from app.services.supabase_service import (
    SupabaseNotConfiguredError,
    SupabaseService,
    get_supabase_service,
)

logger = logging.getLogger(__name__)

_LANGUAGE_LABELS = {
    "en": "English",
    "hi": "Hindi (Devanagari script)",
    "mr": "Marathi (Devanagari script)",
    "kn": "Kannada (Kannada script)",
}

_DISCLAIMERS = {
    "en": (
        "This AI Crop Doctor report provides AI-assisted preliminary crop guidance only. "
        "Automated photo predictions may be incorrect, and a single photograph may not reveal the entire field condition. "
        "Agricultural management depends on local soil, weather, and variety conditions. "
        "Any chemical treatment must strictly follow approved government/product labels and guidance from a qualified Krishi Vigyan Kendra (KVK) or agricultural expert."
    ),
    "hi": (
        "यह AI क्रॉप डॉक्टर रिपोर्ट केवल प्रारंभिक मार्गदर्शन प्रदान करती है। "
        "फ़ोटो-आधारित अनुमान गलत हो सकते हैं और एक फ़ोटो पूरे खेत की स्थिति नहीं दिखा सकती। "
        "फसल प्रबंधन स्थानीय मिट्टी, मौसम और किस्म की स्थिति पर निर्भर करता है। "
        "किसी भी रासायनिक उपचार से पहले स्वीकृत लेबल निर्देशों और कृषि विज्ञान केंद्र (KVK) या योग्य कृषि विशेषज्ञ की सलाह का पालन अनिवार्य है।"
    ),
    "mr": (
        "हा AI क्रॉप डॉक्टर अहवाल केवळ प्राथमिक पीक मार्गदर्शन देतो. "
        "फोटोवर आधारित अंदाज चुकीचे असू शकतात आणि एका फोटोवरून संपूर्ण शेताची स्थिती दिसत नाही. "
        "पीक व्यवस्थापन स्थानिक माती, हवामान आणि वाणानुसार बदलते. "
        "कोणत्याही रासायनिक उपचारापूर्वी मंजूर लेबल सूचना आणि कृषी विज्ञान केंद्र (KVK) किंवा तज्ज्ञ कृषी अधिकाऱ्याचा सल्ला घेणे आवश्यक आहे."
    ),
    "kn": (
        "ಈ AI ಕ್ರಾಪ್ ಡಾಕ್ಟರ್ ವರದಿಯು ಪ್ರಾಥಮಿಕ ಬೆಳೆ ಮಾರ್ಗದರ್ಶನವನ್ನು ಮಾತ್ರ ನೀಡುತ್ತದೆ. "
        "ಫೋಟೋ ಆಧಾರಿತ ಅಂದಾಜುಗಳು ತಪ್ಪಾಗಿರಬಹುದು ಮತ್ತು ಒಂದೇ ಫೋಟೋ ಇಡೀ ಹೊಲದ ಸ್ಥಿತಿಯನ್ನು ತೋರಿಸುವುದಿಲ್ಲ. "
        "ಬೆಳೆ ನಿರ್ವಹಣೆ ಸ್ಥಳೀಯ ಮಣ್ಣು, ಹವಾಮಾನ ಮತ್ತು ತಳಿಯ ಮೇಲೆ ಅವಲಂಬಿತವಾಗಿರುತ್ತದೆ. "
        "ಯಾವುದೇ ರಾಸಾಯನिक ಚಿಕಿತ್ಸೆಯ ಮೊದಲು ಅನುಮೋದಿತ ಲೇಬಲ್ ಸೂಚನೆಗಳು ಮತ್ತು ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರ (KVK) ಅಥವಾ ಕೃಷಿ ತಜ್ಞರ ಸಲಹೆಯನ್ನು ಕಡ್ಡಾಯವಾಗಿ ಪಾಲಿಸಿ."
    ),
}

_SEVEN_DAY_NOTES = {
    "en": "This 7-day plan is for structured field inspection, safe hygiene, and timely expert follow-up. It does not claim or guarantee crop recovery within 7 days.",
    "hi": "यह 7-दिवसीय योजना नियमित खेत निरीक्षण, स्वच्छता और समय पर विशेषज्ञ सलाह के लिए है। यह 7 दिनों में फसल के ठीक होने का दावा या गारंटी नहीं करती।",
    "mr": "ही 7-दिवसांची योजना नियमित शेत तपासणी, स्वच्छता आणि वेळेत तज्ज्ञांचा सल्ला घेण्यासाठी आहे. ती 7 दिवसांत पीक बरे होण्याचा दावा किंवा हमी देत नाही.",
    "kn": "ಈ 7-ದಿನದ ಯೋಜನೆಯು ನಿಯಮಿತ ಹೊಲದ ಪರಿಶೀಲನೆ, ಸ್ವಚ್ಛತೆ ಮತ್ತು ಸಮಯೋಚಿತ ತಜ್ಞರ ಸಲಹೆಗಾಗಿ ಮಾತ್ರ. ಇದು 7 ದಿನಗಳಲ್ಲಿ ಬೆಳೆ ಗುಣವಾಗುತ್ತದೆ ಎಂದು ಖಾತರಿಪಡಿಸುವುದಿಲ್ಲ.",
}

_CROP_DOCTOR_SYSTEM_PROMPT = """You are AgriClaim AI's Crop Doctor, helping farmers understand preliminary vision-model outputs in simple, honest, practical language.

STRICT SAFETY & GROUNDING RULES:
1. NEVER treat Model A, Model B, or Model C predictions as confirmed lab diagnoses. Always explain uncertainty clearly.
2. NEVER invent missing model outputs or average/blend separate model confidence scores. If a model is marked unavailable, say it was unavailable.
3. NEVER invent pesticides, fungicides, insecticides, bactericides, chemical names, dosages, tank mixtures, or spray schedules. Populate `safe_chemical_recommendations` ONLY if an exact verified retrieved source excerpt below explicitly supplies approved chemical guidance for that crop & condition; otherwise leave `safe_chemical_recommendations` empty `[]` and advise contacting a KVK / agricultural expert.
4. Explain immediate actions carefully (inspect nearby plants, check spread, remove affected debris only when appropriate, avoid excess leaf wetness where relevant, seek verification) without disguising generic advice as a confirmed treatment.
5. Build a personalized 4-step 7-day monitoring plan covering "Day 1", "Days 2-3", "Days 4-5", and "Days 6-7" (Days 6-7 must remind the farmer to take a follow-up photo and compare reports). NEVER promise or claim recovery within 7 days.
6. Return ONLY valid JSON matching the requested schema."""


def _normalize_language(language: str | None) -> str:
    code = (language or "en").strip().lower()
    return code if code in _LANGUAGE_LABELS else "en"


def _fmt_label(val: str | None) -> str:
    if not val:
        return "Unknown"
    return str(val).replaceAll("__", " — ").replaceAll("_", " ").strip().title() if hasattr(val, "replaceAll") else (
        str(val).replace("__", " — ").replace("_", " ").strip().title()
    )


def _localize_text(en: str, hi: str, mr: str, kn: str, lang: str) -> str:
    return {"en": en, "hi": hi, "mr": mr, "kn": kn}.get(lang, en)


def compute_followup_comparison(
    previous_row: dict[str, Any],
    current_row: dict[str, Any],
    language: str = "en",
) -> FollowUpComparisonSummary:
    """Conservatively compare two same-crop assessments without overclaiming biological recovery."""
    lang = _normalize_language(language)
    prev_crop = str(previous_row.get("crop_name") or "").strip().lower()
    curr_crop = str(current_row.get("crop_name") or "").strip().lower()
    if prev_crop and curr_crop and prev_crop != curr_crop:
        raise ValueError(
            f"Follow-up comparison requires the same crop ('{prev_crop}' vs '{curr_crop}')."
        )

    prev_a = previous_row.get("model_a_result") or None
    curr_a = current_row.get("model_a_result") or None
    prev_b = previous_row.get("model_b_result") or None
    curr_b = current_row.get("model_b_result") or None
    prev_c = previous_row.get("model_c_result") or None
    curr_c = current_row.get("model_c_result") or None

    deltas: list[FollowUpMetricDelta] = []
    positive_signals = 0
    worsening_signals = 0
    low_conf_flag = False

    # Model A comparison
    if prev_a and curr_a:
        prev_cond = _fmt_label(prev_a.get("predicted_condition"))
        curr_cond = _fmt_label(curr_a.get("predicted_condition"))
        prev_cat = str(prev_a.get("category") or "")
        curr_cat = str(curr_a.get("category") or "")
        prev_conf = prev_a.get("confidence")
        curr_conf = curr_a.get("confidence")
        if (prev_conf is not None and float(prev_conf) < 0.55) or (
            curr_conf is not None and float(curr_conf) < 0.55
        ):
            low_conf_flag = True

        if prev_cat != "healthy" and curr_cat == "healthy":
            positive_signals += 1
            a_summary = _localize_text(
                "Shifted toward healthy appearance",
                "स्वस्थ दिखने की ओर बदलाव",
                "निरोगी दिसण्याकडे बदल",
                "ಆರೋಗ್ಯಕರ ಲಕ್ಷಣದತ್ತ ಬದಲಾವಣೆ",
                lang,
            )
        elif prev_cat == "healthy" and curr_cat != "healthy":
            worsening_signals += 1
            a_summary = _localize_text(
                "New disease or pest signs detected",
                "नए रोग या कीट संकेत मिले",
                "नवीन रोग किंवा किडीची लक्षणे दिसली",
                "ಹೊಸ ರೋಗ ಅಥವಾ ಕೀಟದ ಲಕ್ಷಣ ಕಂಡಿದೆ",
                lang,
            )
        elif prev_a.get("predicted_condition") == curr_a.get("predicted_condition"):
            a_summary = _localize_text(
                "Same main health category predicted",
                "समान मुख्य स्वास्थ्य वर्ग अनुमानित",
                "समान मुख्य आरोग्य वर्ग अंदाज",
                "ಒಂದೇ ಮುಖ್ಯ ಆರೋಗ್ಯ ವರ್ಗ ಅಂದಾಜಿಸಲಾಗಿದೆ",
                lang,
            )
        else:
            a_summary = _localize_text(
                "Predicted condition changed between photos",
                "फ़ोटो के बीच अनुमानित स्थिति बदली",
                "दोन फोटोंमध्ये अंदाज बदलला",
                "ಫೋಟೋಗಳ ನಡುವೆ ಅಂದಾಜು ಬದಲಾಗಿದೆ",
                lang,
            )

        deltas.append(
            FollowUpMetricDelta(
                metric=_localize_text("Leaf & Crop Health", "पत्ती व फसल स्वास्थ्य", "पाने व पीक आरोग्य", "ಎಲೆ ಮತ್ತು ಬೆಳೆ ಆರೋಗ್ಯ", lang),
                previous_value=f"{prev_cond}" + (f" ({float(prev_conf)*100:.0f}%)" if prev_conf is not None else ""),
                current_value=f"{curr_cond}" + (f" ({float(curr_conf)*100:.0f}%)" if curr_conf is not None else ""),
                change_summary=a_summary,
            )
        )
    else:
        deltas.append(
            FollowUpMetricDelta(
                metric=_localize_text("Leaf & Crop Health", "पत्ती व फसल स्वास्थ्य", "पाने व पीक आरोग्य", "ಎಲೆ ಮತ್ತು ಬೆಳೆ ಆರೋಗ್ಯ", lang),
                previous_value=_fmt_label(prev_a.get("predicted_condition")) if prev_a else "Unavailable",
                current_value=_fmt_label(curr_a.get("predicted_condition")) if curr_a else "Unavailable",
                change_summary=_localize_text("Incomplete health comparison", "अधूरी तुलना", "अपूर्ण तुलना", "ಅಪೂರ್ಣ ಹೋಲಿಕೆ", lang),
            )
        )

    # Model B damage extent comparison
    if prev_b and curr_b:
        prev_ext = prev_b.get("estimated_extent_pct")
        curr_ext = curr_b.get("estimated_extent_pct")
        prev_conf_b = prev_b.get("confidence")
        curr_conf_b = curr_b.get("confidence")
        if (prev_conf_b is not None and float(prev_conf_b) < 0.55) or (
            curr_conf_b is not None and float(curr_conf_b) < 0.55
        ):
            low_conf_flag = True

        if prev_ext is not None and curr_ext is not None:
            ext_diff = float(curr_ext) - float(prev_ext)
            if ext_diff <= -10.0:
                positive_signals += 1
            elif ext_diff >= 10.0:
                worsening_signals += 1
            b_summary = f"{ext_diff:+.1f} percentage pts"
        else:
            b_summary = "Comparable extent unavailable"

        deltas.append(
            FollowUpMetricDelta(
                metric=_localize_text("Visible Damage Extent", "दिखाई देने वाला नुकसान", "दिसणारे नुकसान प्रमाण", "ಕಾಣುವ ಹಾನಿ ಪ್ರಮಾಣ", lang),
                previous_value=f"{prev_b.get('damage_label')} (~{round(float(prev_ext or 0))}%)",
                current_value=f"{curr_b.get('damage_label')} (~{round(float(curr_ext or 0))}%)",
                change_summary=b_summary,
            )
        )

    # Model C drought & growth stage comparison
    if prev_c and curr_c:
        prev_gs = (prev_c.get("growth_stage") or {}).get("label") or "Unavailable"
        curr_gs = (curr_c.get("growth_stage") or {}).get("label") or "Unavailable"
        prev_dr = (prev_c.get("drought") or {}).get("probability")
        curr_dr = (curr_c.get("drought") or {}).get("probability")

        dr_summary = "Growth stage check"
        if prev_dr is not None and curr_dr is not None:
            dr_diff_pct = (float(curr_dr) - float(prev_dr)) * 100.0
            if dr_diff_pct <= -15.0:
                positive_signals += 1
            elif dr_diff_pct >= 15.0:
                worsening_signals += 1
            dr_summary = f"Water stress {dr_diff_pct:+.0f} percentage pts"

        deltas.append(
            FollowUpMetricDelta(
                metric=_localize_text("Growth & Drought Signal", "वृद्धि व सूखा संकेत", "वाढ व दुष्काळ संकेत", "ಬೆಳವಣಿಗೆ ಮತ್ತು ಬರ ಸೂಚನೆ", lang),
                previous_value=f"{prev_gs}" + (f" · Drought {float(prev_dr)*100:.0f}%" if prev_dr is not None else ""),
                current_value=f"{curr_gs}" + (f" · Drought {float(curr_dr)*100:.0f}%" if curr_dr is not None else ""),
                change_summary=dr_summary,
            )
        )

    if low_conf_flag or (positive_signals > 0 and worsening_signals > 0) or (
        positive_signals == 0 and worsening_signals == 0
    ):
        trend = "inconclusive"
        explanation = _localize_text(
            "Comparison between the two photos is inconclusive. Either visible differences are small, signals point in mixed directions, or prediction confidence is too low to judge change reliably.",
            "दोनों फ़ोटो के बीच तुलना अनिर्णायक है। या तो अंतर बहुत कम है, संकेत मिले-जुले हैं, या बदलाव तय करने के लिए निश्चितता कम है।",
            "दोन्ही फोटोंमधील तुलना अनिर्णित आहे. बदल खूप लहान आहेत, संकेत संमिश्र आहेत, किंवा बदलाचा ठोस अंदाज बांधण्यासाठी खात्री कमी आहे.",
            "ಎರಡು ಫೋಟೋಗಳ ನಡುವಿನ ಹೋಲಿಕೆ ಅನಿರ್ಣಾಯಕವಾಗಿದೆ. ವ್ಯತ್ಯಾಸಗಳು ಚಿಕ್ಕದಾಗಿವೆ, ಮಿಶ್ರ ಸೂಚನೆಗಳಿವೆ, ಅಥವಾ ನಿಖರತೆ ಕಡಿಮೆಯಿದೆ.",
            lang,
        )
    elif worsening_signals > 0:
        trend = "possible_worsening"
        explanation = _localize_text(
            "Follow-up predictions suggest possible worsening in visible stress or damage compared with the earlier photo. Inspect the field closely and consult an agricultural expert.",
            "नई फ़ोटो के अनुमान पिछली फ़ोटो की तुलना में फसल तनाव या नुकसान बढ़ने का संकेत देते हैं। खेत का निरीक्षण करें और कृषि विशेषज्ञ से सलाह लें।",
            "मागील फोटोच्या तुलनेत नवीन फोटोमध्ये ताण किंवा नुकसान वाढल्याचे संकेत दिसत आहेत. शेताची तपासणी करून कृषी तज्ज्ञांचा सल्ला घ्या.",
            "ಹಿಂದಿನ ಫೋಟೋಗೆ ಹೋಲಿಸಿದರೆ ಹೊಸ ಫೋಟೋದಲ್ಲಿ ಬೆಳೆ ಒತ್ತಡ ಅಥವಾ ಹಾನಿ ಹೆಚ್ಚಾಗಿರುವ ಸಾಧ್ಯತೆ ಇದೆ. ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿ ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            lang,
        )
    else:
        trend = "likely_improvement"
        explanation = _localize_text(
            "Follow-up predictions show lower visible damage or healthier leaf signals than the earlier photo. Continue monitoring and verify progress in the field.",
            "नई फ़ोटो के अनुमान पिछली फ़ोटो की तुलना में कम नुकसान या बेहतर पत्ती स्थिति दिखाते हैं। खेत में प्रत्यक्ष जांच जारी रखें।",
            "मागील फोटोच्या तुलनेत नवीन फोटोमध्ये नुकसान कमी किंवा पाने निरोगी असल्याचे संकेत आहेत. शेतात प्रत्यक्ष पाहणी सुरू ठेवा.",
            "ಹಿಂದಿನ ಫೋಟೋಗೆ ಹೋಲಿಸಿದರೆ ಹೊಸ ಫೋಟೋದಲ್ಲಿ ಕಡಿಮೆ ಹಾನಿ ಅಥವಾ ಉತ್ತಮ ಎಲೆ ಲಕ್ಷಣಗಳು ಕಂಡಿವೆ. ಹೊಲದಲ್ಲಿ ಪರಿಶೀಲನೆ ಮುಂದುವರಿಸಿ.",
            lang,
        )

    caveat = _localize_text(
        "Important Scientific Notice: Changes in AI model predictions or confidence percentages between two photographs do NOT prove biological recovery or deterioration on their own. Differences can arise from sunlight, camera angle, framing distance, or plant age.",
        "महत्वपूर्ण वैज्ञानिक सूचना: दो फ़ोटो के बीच AI अनुमानों या प्रतिशत में अंतर अकेले जैविक सुधार या गिरावट को साबित नहीं करता। धूप, कैमरे का कोण, दूरी या पौधे की उम्र बदलने से भी अंतर आ सकता है।",
        "महत्त्वाची वैज्ञानिक सूचना: दोन फोटोंमधील AI अंदाज किंवा टक्केवारीतील फरक हा केवळ जैविक सुधारणा किंवा बिघाड सिद्ध करत नाही. सूर्यप्रकाश, कॅमेऱ्याचा कोन, अंतर किंवा पिकाचे वय यामुळेही फरक पडू शकतो.",
        "ಪ್ರಮುಖ ವೈಜ್ಞಾನಿಕ ಸೂಚನೆ: ಎರಡು ಫೋಟೋಗಳ ನಡುವಿನ AI ಅಂದಾಜು ಅಥವಾ ಶೇಕಡಾವಾರು ವ್ಯತ್ಯಾಸವಷ್ಟೇ ಜೈವಿಕ ಚೇತರಿಕೆ ಅಥವಾ ಹಾನಿಯನ್ನು ಸಾಬೀತುಪಡಿಸುವುದಿಲ್ಲ. ಬಿಸಿಲು, ಕ್ಯಾಮರಾ ಕೋನ ಅಥವಾ ಅಂತರದಿಂದಲೂ ಬದಲಾವಣೆ ಆಗಬಹುದು.",
        lang,
    )

    return FollowUpComparisonSummary(
        previous_assessment_id=str(previous_row.get("id") or ""),
        current_assessment_id=str(current_row.get("id") or ""),
        crop_name=current_row.get("crop_name") or previous_row.get("crop_name"),
        previous_date=previous_row.get("created_at"),
        current_date=current_row.get("created_at"),
        overall_trend=trend,
        trend_explanation=explanation,
        metric_deltas=deltas,
        scientific_caveat=caveat,
    )


class CropDoctorService:
    """Generates and persists farmer-friendly AI Crop Doctor reports grounded in ML outputs & agri RAG."""

    def __init__(
        self,
        settings: BackendSettings | None = None,
        supabase_service: SupabaseService | None = None,
        agri_knowledge_service: AgriKnowledgeService | None = None,
        genai_client: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.supabase_service = supabase_service or get_supabase_service()
        self.agri_knowledge_service = agri_knowledge_service or get_agri_knowledge_service()
        self._genai_client = genai_client
        self._lock = threading.Lock()

    def _get_genai_client(self) -> Any:
        if self._genai_client is not None:
            return self._genai_client
        if not self.settings.is_gemini_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        with self._lock:
            if self._genai_client is None:
                self._genai_client = genai.Client(api_key=self.settings.gemini_api_key)
            return self._genai_client

    def _build_per_model_confidences(
        self,
        model_a: dict[str, Any] | None,
        model_b: dict[str, Any] | None,
        model_c: dict[str, Any] | None,
    ) -> list[PerModelConfidenceItem]:
        items: list[PerModelConfidenceItem] = []
        if model_a and model_a.get("confidence") is not None:
            items.append(
                PerModelConfidenceItem(
                    model_label="Model A (Leaf Health Check)",
                    metric_label="Condition prediction confidence",
                    score=round(float(model_a["confidence"]), 4),
                    note=(
                        "Low confidence — verify visually or consult an expert."
                        if float(model_a["confidence"]) < 0.55
                        else None
                    ),
                )
            )
        if model_b and model_b.get("confidence") is not None:
            items.append(
                PerModelConfidenceItem(
                    model_label="Model B (Crop Damage Check)",
                    metric_label="Damage classification confidence",
                    score=round(float(model_b["confidence"]), 4),
                    note=(
                        "Low confidence — wind/flood or mixed field stress requires manual inspection."
                        if float(model_b["confidence"]) < 0.55
                        else None
                    ),
                )
            )
        if model_c and (model_c.get("growth_stage") or {}).get("confidence") is not None:
            gs_conf = float(model_c["growth_stage"]["confidence"])
            items.append(
                PerModelConfidenceItem(
                    model_label="Model C (Growth Stage & Drought Check)",
                    metric_label="Growth stage confidence",
                    score=round(gs_conf, 4),
                    note=(
                        "Trained primarily on Kenyan maize plots; treat non-maize stage estimates cautiously."
                        if model_c.get("unsupported_domain_notice")
                        else None
                    ),
                )
            )
        return items

    def _build_fallback_report(
        self,
        assessment_row: dict[str, Any],
        crop_name: str | None,
        crop_source: str,
        farmer_location: str | None,
        farmer_symptoms: str | None,
        references: list[dict[str, Any]],
        docs_count: int,
        followup: FollowUpComparisonSummary | None,
        language: str,
    ) -> CropDoctorStructuredReport:
        ma = assessment_row.get("model_a_result") or None
        mb = assessment_row.get("model_b_result") or None
        mc = assessment_row.get("model_c_result") or None

        availability = CropDoctorModelAvailability(
            disease_detection_available=bool(ma),
            crop_damage_available=bool(mb),
            crop_condition_available=bool(mc),
        )
        overview = CropDoctorOverviewSection(
            crop_name=_fmt_label(crop_name) if crop_name else None,
            crop_source=crop_source,  # type: ignore[arg-type]
            assessment_date=assessment_row.get("created_at"),
            image_reference=assessment_row.get("image_path"),
            overall_status=str(assessment_row.get("assessment_status") or "unknown"),
            model_availability=availability,
            farmer_location=farmer_location,
        )

        # What may be wrong (strictly from real ML outputs)
        primary_finding = (
            _fmt_label(ma.get("predicted_condition"))
            if ma and ma.get("predicted_condition")
            else (mb.get("damage_label") if mb and mb.get("damage_label") else "No single primary finding available")
        )
        cat = str(ma.get("category") or (mb.get("predicted_class") if mb else "unavailable"))
        secondary: list[str] = []
        if mb and mb.get("damage_label"):
            secondary.append(f"Visible stress/damage check: {mb.get('damage_label')}")
        if mc:
            gs = (mc.get("growth_stage") or {}).get("label")
            if gs:
                secondary.append(f"Growth stage: {gs}")
            dr = mc.get("drought") or {}
            if dr.get("predicted_drought"):
                secondary.append(
                    f"Drought signal indicated ({float(dr.get('probability') or 0)*100:.0f}%)"
                )
            for flag in (mc.get("disturbances") or {}).get("predicted_flags") or []:
                if "none" not in str(flag).lower():
                    secondary.append(f"Field disturbance signal: {flag}")

        evidence: list[str] = []
        if ma:
            evidence.append(
                f"Leaf/crop check identified '{_fmt_label(ma.get('predicted_condition'))}' "
                f"with separate confidence {float(ma.get('confidence') or 0)*100:.1f}%."
            )
            if ma.get("pathogen_or_agent") and ma.get("pathogen_or_agent") != "None":
                evidence.append(f"Associated causal agent class in training taxonomy: {ma['pathogen_or_agent']}.")
        if mb:
            evidence.append(
                f"Plot damage check reported '{mb.get('damage_label')}' covering about "
                f"{mb.get('estimated_extent_pct')}% of the visible frame."
            )
        if mc and (mc.get("drought") or {}).get("probability") is not None:
            evidence.append(
                f"Drought stress signal measured at {float(mc['drought']['probability'])*100:.1f}% probability."
            )
        if farmer_symptoms:
            evidence.append(f"Farmer-reported field notes: {farmer_symptoms}")

        if ma and ma.get("category") == "healthy" and (not mb or not mb.get("is_damage")):
            plain_exp = _localize_text(
                "The uploaded photo mainly shows healthy foliage without strong signs of disease or damage. Still check other parts of the field before making decisions.",
                "अपलोड की गई फ़ोटो में मुख्यतः स्वस्थ पत्तियाँ दिखाई देती हैं और गंभीर रोग या नुकसान के संकेत नहीं मिले। फिर भी निर्णय से पहले खेत के अन्य हिस्सों की जांच करें।",
                "अपलोड केलेल्या फोटोमध्ये प्रामुख्याने निरोगी पाने दिसतात आणि तीव्र रोग किंवा नुकसानाची लक्षणे आढळली नाहीत. तरीही निर्णय घेण्यापूर्वी शेतातील इतर भागांची पाहणी करा.",
                "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ಫೋಟೋದಲ್ಲಿ ಮುಖ್ಯವಾಗಿ ಆರೋಗ್ಯಕರ ಎಲೆಗಳು ಕಾಣಿಸುತ್ತವೆ ಮತ್ತು ತೀವ್ರ ರೋಗ ಅಥವಾ ಹಾನಿಯ ಲಕ್ಷಣಗಳು ಕಂಡಿಲ್ಲ. ಆದರೂ ನಿರ್ಧಾರದ ಮೊದಲು ಹೊಲದ ಉಳಿದ ಭಾಗಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
                language,
            )
        else:
            plain_exp = _localize_text(
                f"Based on the available photo checks, the main concern observed is {primary_finding}. Because visual AI checks can confuse similar leaf spots or lighting conditions, treat this as a screening clue rather than a confirmed lab diagnosis.",
                f"उपलब्ध फ़ोटो जांच के आधार पर मुख्य संभावित समस्या '{primary_finding}' दिखती है। चूंकि मिलते-जुलते धब्बों या रोशनी से अनुमान बदल सकते हैं, इसे पक्के निदान के बजाय प्रारंभिक संकेत मानें।",
                f"उपलब्ध फोटो तपासणीनुसार मुख्य संभाव्य समस्या '{primary_finding}' दिसते. सारख्या ठिपक्यांमुळे किंवा प्रकाशामुळे अंदाज बदलू शकतात, त्यामुळे याला अंतिम निदान न मानता प्राथमिक संकेत समजा.",
                f"ಲಭ್ಯವಿರುವ ಫೋಟೋ ಪರಿಶೀಲನೆಯ ಆಧಾರದ ಮೇಲೆ '{primary_finding}' ಮುಖ್ಯ ಸಮಸ್ಯೆಯಾಗಿ ಕಾಣುತ್ತದೆ. ಒಂದೇ ರೀತಿಯ ಕಲೆಗಳು ಅಥವಾ ಬೆಳಕಿನಿಂದ ಅಂದಾಜು ಬದಲಾಗಬಹುದು, ಆದ್ದರಿಂದ ಇದನ್ನು ಪ್ರಾಥಮಿಕ ಸೂಚನೆಯಾಗಿ ಮಾತ್ರ ಪರಿಗಣಿಸಿ.",
                language,
            )

        what_may_be_wrong = CropDoctorConditionSection(
            primary_finding=primary_finding,
            condition_category=cat,
            secondary_findings=secondary,
            plain_explanation=plain_exp,
            supporting_evidence=evidence,
            per_model_confidences=self._build_per_model_confidences(ma, mb, mc),
            uncertainty_disclaimer=_localize_text(
                "These automated photo predictions are not a confirmed laboratory or field diagnosis and must be verified before treatment.",
                "ये स्वचालित फ़ोटो अनुमान प्रमाणित निदान नहीं हैं; किसी भी उपचार से पहले खेत में पुष्टि करें।",
                "हे स्वयंचलित फोटो अंदाज प्रमाणित निदान नाहीत; उपचारापूर्वी शेतात खात्री करून घ्या.",
                "ಈ ಸ್ವಯಂಚಾಲಿತ ಫೋಟೋ ಅಂದಾಜುಗಳು ದೃಢೀಕೃತ ರೋಗನಿರ್ಣಯವಲ್ಲ; ಚಿಕಿತ್ಸೆಯ ಮೊದಲು ದೃಢಪಡಿಸಿಕೊಳ್ಳಿ.",
                language,
            ),
        )

        # Visible damage & severity
        if mb:
            ext = mb.get("estimated_extent_pct")
            damage_sec = CropDoctorDamageSection(
                available=True,
                damage_category=mb.get("damage_label"),
                damage_code=mb.get("predicted_class"),
                estimated_visible_extent_pct=float(ext) if ext is not None else None,
                severity_summary=f"{mb.get('damage_label')} — about {round(float(ext or 0))}% visible impact",
                what_extent_means=_localize_text(
                    "This percentage estimates how much of the crop visible inside this single photograph appears stressed or damaged.",
                    "यह प्रतिशत दर्शाता है कि इस एक फ़ोटो में दिख रही फसल का लगभग कितना हिस्सा प्रभावित दिखता है।",
                    "ही टक्केवारी या एका फोटोमध्ये दिसणाऱ्या पिकाचा अंदाजे किती भाग बाधित आहे हे दर्शवते.",
                    "ಈ ಶೇಕಡಾವಾರು ಈ ಒಂದೇ ಫೋಟೋದಲ್ಲಿ ಕಾಣುವ ಬೆಳೆಯ ಎಷ್ಟು ಭಾಗ ಹಾನಿಗೊಳಗಾಗಿದೆ ಎಂಬುದನ್ನು ತೋರಿಸುತ್ತದೆ.",
                    language,
                ),
                single_photo_limitations=_localize_text(
                    "One close-up or corner photograph cannot measure total damage across the entire field or prove exact yield loss.",
                    "एक नज़दीकी या कोने की फ़ोटो पूरे खेत के कुल नुकसान या वास्तविक उपज हानि को नहीं माप सकती।",
                    "एका जवळच्या किंवा कोपऱ्यातील फोटोवरून संपूर्ण शेतातील एकूण नुकसान किंवा निश्चित उत्पादन घट मोजता येत नाही.",
                    "ಒಂದು ಹತ್ತಿರದ ಅಥವಾ ಮೂಲೆಯ ಫೋಟೋ ಇಡೀ ಹೊಲದ ಒಟ್ಟು ಹಾನಿ ಅಥವಾ ನಿಖರ ಇಳುವರಿ ನಷ್ಟವನ್ನು ಅಳೆಯಲು ಸಾಧ್ಯವಿಲ್ಲ.",
                    language,
                ),
            )
        else:
            damage_sec = CropDoctorDamageSection(
                available=False,
                severity_summary="Visible damage check was unavailable for this assessment.",
                what_extent_means="No damage extent percentage was generated because the damage check did not complete.",
                single_photo_limitations="Walk across multiple rows in your field to check how widespread the problem is.",
            )

        immediate_actions = [
            _localize_text(
                "Walk 4–5 rows in different corners of your plot to check whether nearby plants show similar symptoms.",
                "अपने खेत के अलग-अलग हिस्सों में 4–5 पंक्तियाँ देखें कि आसपास के पौधों में भी ऐसे लक्षण हैं या नहीं।",
                "शेतातील वेगवेगळ्या भागांतील 4–5 ओळी तपासा की शेजारच्या झाडांवरही अशीच लक्षणे दिसतात का.",
                "ಹತ್ತಿರದ ಗಿಡಗಳಲ್ಲೂ ಇದೇ ರೀತಿಯ ಲಕ್ಷಣಗಳು ಕಾಣಿಸುತ್ತವೆಯೇ ಎಂದು ನೋಡಲು ಹೊಲದ 4–5 ಸಾಲುಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
                language,
            ),
            _localize_text(
                "Check the undersides of leaves, stems, and root collar closely before deciding on any intervention.",
                "कोई भी कदम उठाने से पहले पत्तियों के निचले हिस्से, तने और जड़ के पास अच्छी तरह जांचें।",
                "कोणताही उपाय करण्यापूर्वी पानांची खालची बाजू, खोड आणि मुळाजवळ नीट तपासा.",
                "ಯಾವುದೇ ಕ್ರಮ ಕೈಗೊಳ್ಳುವ ಮೊದಲು ಎಲೆಗಳ ಕೆಳಭಾಗ, ಕಾಂಡ ಮತ್ತು ಬೇರಿನ ಬಳಿ ಸೂಕ್ಷ್ಮವಾಗಿ ಪರಿಶೀಲಿಸಿ.",
                language,
            ),
            _localize_text(
                "Avoid unnecessary overhead watering or evening leaf wetness if leaf spots or fungal symptoms are suspected.",
                "यदि पत्ती पर धब्बे या फफूंद के लक्षण दिखें तो अनावश्यक छिड़काव सिंचाई या शाम को पत्तियाँ गीली करने से बचें।",
                "पानांवर ठिपके किंवा बुरशीची लक्षणे दिसल्यास संध्याकाळी पाने ओलसर राहतील अशी अनावश्यक सिंचन टाळा.",
                "ಎಲೆ ಕಲೆಗಳು ಅಥವಾ ಶಿಲೀಂಧ್ರ ಲಕ್ಷಣಗಳು ಕಂಡರೆ ಸಂಜೆಯ ವೇಳೆ ಎಲೆಗಳು ಒದ್ದೆಯಾಗುವ ನೀರಾವರಿಯನ್ನು ತಪ್ಪಿಸಿ.",
                language,
            ),
            _localize_text(
                "Collect or prune heavily affected fallen plant debris only where appropriate and hygienic, without mixing healthy leaves.",
                "यदि संभव हो और सुरक्षित हो तो बहुत अधिक खराब पत्तियाँ या गिरा हुआ कचरा स्वस्थ पौधों से अलग रखें।",
                "योग्य व स्वच्छ वाटल्यास अत्यंत खराब झालेली पाने किंवा गळालेला पालापाचोळा निरोगी झाडांपासून वेगळा ठेवा.",
                "ಸೂಕ್ತವಾಗಿದ್ದರೆ ತೀವ್ರವಾಗಿ ಹಾನಿಗೊಳಗಾದ ಎಲೆಗಳು ಅಥವಾ ಬಿದ್ದ ಕಸವನ್ನು ಆರೋಗ್ಯಕರ ಗಿಡಗಳಿಂದ ದೂರವಿಡಿ.",
                language,
            ),
        ]

        verified_avail = len(references) > 0
        verified_practices = (
            [f"{r['source_name']}: {r['excerpt']}" for r in references[:3]]
            if verified_avail
            else []
        )
        chem_notice = (
            "Verified advisory excerpts were retrieved below; apply any chemical input ONLY after verifying crop, target pest/disease, regional label rate, and local agriculture officer confirmation."
            if verified_avail
            else _localize_text(
                "No verified ICAR, KVK, or agricultural university chemical recommendation documents are currently available for this crop and condition. Specific pesticide or fungicide names, dosages, and mixtures are intentionally withheld. Consult your nearest Krishi Vigyan Kendra (KVK) or agriculture officer before spraying.",
                "इस फसल व स्थिति के लिए अभी सत्यापित ICAR/KVK रासायनिक सलाह दस्तावेज़ उपलब्ध नहीं हैं। किसी भी कीटनाशक या फफूंदनाशक का नाम या मात्रा अनुमान से नहीं बताई गई है। छिड़काव से पहले अपने नज़दीकी कृषि विज्ञान केंद्र (KVK) या कृषि अधिकारी से सलाह लें।",
                "या पिकासाठी व स्थितीसाठी सध्या प्रमाणित ICAR/KVK रासायनिक सल्ला दस्तऐवज उपलब्ध नाहीत. कोणतेही कीटकनाशक किंवा बुरशीनाशक व त्यांचे प्रमाण अंदाजाने दिलेले नाही. फवारणीपूर्वी जवळच्या कृषी विज्ञान केंद्र (KVK) किंवा कृषी अधिकाऱ्यांचा सल्ला घ्या.",
                "ಈ ಬೆಳೆ ಮತ್ತು ಸ್ಥಿತಿಗೆ ಪ್ರಮಾಣೀಕೃತ ICAR/KVK ರಾಸಾಯನಿಕ ಸಲಹಾ ದಾಖಲೆಗಳು ಲಭ್ಯವಿಲ್ಲ. ಯಾವುದೇ ಕೀಟನಾಶಕ ಅಥವಾ ಶಿಲೀಂಧ್ರನಾಶಕದ ಹೆಸರು ಮತ್ತು ಪ್ರಮಾಣವನ್ನು ಊಹೆಯ ಮೇಲೆ ನೀಡಿಲ್ಲ. ಸಿಂಪಡಿಸುವ ಮೊದಲು ನಿಮ್ಮ ಹತ್ತಿರದ ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರ (KVK) ಅಥವಾ ಕೃಷಿ ಅಧಿಕಾರಿಯನ್ನು ಸಂಪರ್ಕಿಸಿ.",
                language,
            )
        )

        protection = CropDoctorProtectionSection(
            verified_guidance_available=verified_avail,
            preventive_practices=verified_practices or [
                "Maintain field sanitation by clearing weeds and monitoring field borders regularly.",
                "Ensure balanced irrigation and proper field drainage to prevent prolonged root or canopy stress.",
            ],
            spread_management=[
                "Inspect neighboring plots and wash hands/tools before moving from affected patches to healthy rows.",
                "Do not apply unverified chemical mixtures.",
            ],
            irrigation_and_hygiene=[
                "Water at the root zone in morning hours when possible so foliage dries quickly.",
                "Check soil moisture 10–15 cm deep before irrigating if drought stress was flagged.",
            ],
            crop_specific_notes=(
                [f"Detected crop context: {_fmt_label(crop_name)}. Keep cultivar-specific sowing/harvest records ready for your KVK advisor."]
                if crop_name
                else ["Confirm exact crop variety with your local agricultural advisor."]
            ),
            safe_chemical_recommendations=[],
            chemical_treatment_notice=chem_notice,
            expert_consultation_required=True,
        )

        followup_reminder = (
            "Upload a follow-up photograph and compare against your earlier record to check trend direction (keeping in mind photo lighting changes)."
            if followup is None
            else "Upload your next Day 6–7 follow-up photograph in clear daylight at a similar angle to track changes carefully."
        )

        plan = [
            ActionPlanPhase(
                day_range=_localize_text("Day 1", "दिन 1", "दिवस 1", "ದಿನ 1", language),
                title=_localize_text("Initial Field Inspection & Hygiene", "प्रारंभिक खेत जांच व स्वच्छता", "प्राथमिक शेत पाहणी व स्वच्छता", "ಪ್ರಾಥಮಿಕ ಹೊಲ ಪರಿಶೀಲನೆ", language),
                tasks=immediate_actions[:2],
                monitoring_focus=f"Count how many plants in 10 sampled spots show signs similar to {primary_finding}.",
            ),
            ActionPlanPhase(
                day_range=_localize_text("Days 2–3", "दिन 2–3", "दिवस 2–3", "ದಿನ 2–3", language),
                title=_localize_text("Monitor Spread & Follow Preventive Care", "फैलाव की निगरानी व रोकथाम", "प्रसार निरीक्षण व प्रतिबंधात्मक काळजी", "ಹರಡುವಿಕೆ ಗಮನಿಸಿ ಮತ್ತು ತಡೆ ಕ್ರಮ ಪಾಲಿಸಿ", language),
                tasks=[
                    "Check if spots, wilting, or insect feeding moved onto new upper leaves.",
                    "Maintain clean field borders, remove heavy weed competition if safe, and avoid excess foliage wetting.",
                ],
                monitoring_focus="Watch new top growth and check soil moisture below the surface.",
            ),
            ActionPlanPhase(
                day_range=_localize_text("Days 4–5", "दिन 4–5", "दिवस 4–5", "ದಿನ 4–5", language),
                title=_localize_text("Reassess Severity & Consult KVK If Worsening", "गंभीरता दोबारा जांचें और विशेषज्ञ सलाह लें", "तीव्रता पुन्हा तपासा व तज्ज्ञ सल्ला घ्या", "ತೀವ್ರತೆ ಮರುಪರಿಶೀಲಿಸಿ ಮತ್ತು ತಜ್ಞರನ್ನು ಸಂಪರ್ಕಿಸಿ", language),
                tasks=[
                    "Compare affected leaf counts with your Day 1 notes.",
                    "Contact a KVK agronomist or agriculture officer if symptoms spread quickly or before choosing any approved spray.",
                ],
                monitoring_focus="Look for any rapid yellowing, lodging, pest buildup, or secondary rot.",
            ),
            ActionPlanPhase(
                day_range=_localize_text("Days 6–7", "दिन 6–7", "दिवस 6–7", "ದಿನ 6–7", language),
                title=_localize_text("Upload Follow-Up Photo & Review Progress", "फॉलो-अप फ़ोटो अपलोड करें व समीक्षा करें", "फॉलो-अप फोटो अपलोड करा व तुलना पहा", "ಫಾಲೋ-ಅಪ್ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಮತ್ತು ಪರಿಶೀಲಿಸಿ", language),
                tasks=[
                    followup_reminder,
                    "Save or download the updated PDF/Crop Doctor report to share during field visits.",
                ],
                monitoring_focus="Use similar daylight and framing when taking the follow-up photograph.",
            ),
        ]

        expert_triggers = [
            "Model certainty is uncertain/low or leaf symptoms could match more than one disease or nutrient issue.",
            "Symptoms are spreading quickly across new leaves or neighboring rows within 24–72 hours.",
            "Visible damage is heavy, or wind/flood/hail damage occurred (requires in-person inspection).",
            "Multiple stresses appear together (for example, both leaf disease spots and drought stress).",
            "Before buying or spraying any chemical pesticide, fungicide, or mixture — confirm approved labels with a KVK or agriculture officer.",
        ]

        formatted_refs = [
            AgriKnowledgeReference(
                chunk_id=r["chunk_id"],
                document_name=r["document_name"],
                source_name=r["source_name"],
                source_reference=r["source_reference"],
                applicable_crop=r.get("applicable_crop"),
                relevant_condition=r.get("relevant_condition"),
                region=r.get("region"),
                last_verified_date=r.get("last_verified_date"),
                page_number=r.get("page_number"),
                section_heading=r.get("section_heading"),
                similarity=r["similarity"],
                excerpt=r["excerpt"],
            )
            for r in references
        ]

        verified_status_msg = (
            f"Retrieved {len(formatted_refs)} excerpt(s) from verified agricultural advisory document(s)."
            if formatted_refs
            else (
                "Verified agricultural advisory database currently has 0 indexed documents matching this query. Recommending KVK/agricultural expert consultation."
                if docs_count == 0
                else "No indexed agricultural advisory matched this crop/condition above threshold. Recommending KVK/agricultural expert consultation."
            )
        )

        return CropDoctorStructuredReport(
            crop_overview=overview,
            what_may_be_wrong=what_may_be_wrong,
            visible_damage_and_severity=damage_sec,
            immediate_actions=immediate_actions,
            immediate_actions_note="General inspection and hygiene precautions grounded in available outputs; not a confirmed prescription.",
            crop_protection_and_prevention=protection,
            seven_day_action_plan=plan,
            seven_day_plan_note=_SEVEN_DAY_NOTES[language],
            when_to_seek_expert_help=expert_triggers,
            sources_and_disclaimer=CropDoctorSourcesSection(
                verified_guidance_status=verified_status_msg,
                retrieved_references=formatted_refs,
                disclaimer=_DISCLAIMERS[language],
            ),
        )

    def _call_gemini_structured(
        self,
        assessment_row: dict[str, Any],
        crop_name: str | None,
        farmer_location: str | None,
        farmer_symptoms: str | None,
        references: list[dict[str, Any]],
        followup: FollowUpComparisonSummary | None,
        baseline: CropDoctorStructuredReport,
        language: str,
    ) -> CropDoctorStructuredReport:
        client = self._get_genai_client()
        lang_label = _LANGUAGE_LABELS[language]

        facts_bundle = {
            "language": lang_label,
            "crop_name": crop_name,
            "farmer_location": farmer_location,
            "farmer_symptoms": farmer_symptoms,
            "model_a_disease": assessment_row.get("model_a_result"),
            "model_b_damage": assessment_row.get("model_b_result"),
            "model_c_condition": assessment_row.get("model_c_result"),
            "followup_comparison": followup.model_dump() if followup else None,
            "verified_agri_references": [
                {
                    "source_name": r["source_name"],
                    "source_reference": r["source_reference"],
                    "applicable_crop": r.get("applicable_crop"),
                    "relevant_condition": r.get("relevant_condition"),
                    "region": r.get("region"),
                    "last_verified_date": r.get("last_verified_date"),
                    "excerpt": r.get("raw_content") or r.get("excerpt"),
                }
                for r in references
            ],
        }

        prompt = (
            f"Write farmer-friendly narrative fields in {lang_label} using ONLY the verified assessment facts and references below.\n"
            "Return JSON with EXACT top-level keys:\n"
            "{\n"
            '  "plain_explanation": string,\n'
            '  "uncertainty_disclaimer": string,\n'
            '  "what_extent_means": string,\n'
            '  "single_photo_limitations": string,\n'
            '  "immediate_actions": [string],\n'
            '  "preventive_practices": [string],\n'
            '  "spread_management": [string],\n'
            '  "irrigation_and_hygiene": [string],\n'
            '  "crop_specific_notes": [string],\n'
            '  "safe_chemical_recommendations": [{"product_or_active_ingredient": string, "target_condition": string, "verified_guidance_summary": string, "source_name": string, "source_reference": string, "applicable_crop": string|null, "region": string|null, "last_verified_date": string|null}],\n'
            '  "chemical_treatment_notice": string,\n'
            '  "seven_day_action_plan": [{"day_range": string, "title": string, "tasks": [string], "monitoring_focus": string}],\n'
            '  "when_to_seek_expert_help": [string]\n'
            "}\n"
            "IMPORTANT: If `verified_agri_references` is empty, `safe_chemical_recommendations` MUST be `[]`.\n\n"
            f"INPUT FACTS JSON:\n{json.dumps(facts_bundle, ensure_ascii=False)}"
        )

        resp = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=_CROP_DOCTOR_SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.2,
                max_output_tokens=1800,
            ),
        )
        raw_text = (getattr(resp, "text", None) or "").strip()
        if not raw_text:
            raise RuntimeError("Gemini returned empty response.")
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise RuntimeError("Gemini response JSON is not an object.")

        # Merge Gemini narrative cleanly onto strictly-grounded baseline numbers/models
        report = baseline.model_copy(deep=True)
        if isinstance(parsed.get("plain_explanation"), str) and parsed["plain_explanation"].strip():
            report.what_may_be_wrong.plain_explanation = parsed["plain_explanation"].strip()
        if isinstance(parsed.get("uncertainty_disclaimer"), str) and parsed["uncertainty_disclaimer"].strip():
            report.what_may_be_wrong.uncertainty_disclaimer = parsed["uncertainty_disclaimer"].strip()
        if isinstance(parsed.get("what_extent_means"), str) and parsed["what_extent_means"].strip():
            report.visible_damage_and_severity.what_extent_means = parsed["what_extent_means"].strip()
        if isinstance(parsed.get("single_photo_limitations"), str) and parsed["single_photo_limitations"].strip():
            report.visible_damage_and_severity.single_photo_limitations = parsed["single_photo_limitations"].strip()
        if isinstance(parsed.get("immediate_actions"), list) and parsed["immediate_actions"]:
            report.immediate_actions = [str(x).strip() for x in parsed["immediate_actions"] if str(x).strip()][:6]

        for attr in ("preventive_practices", "spread_management", "irrigation_and_hygiene", "crop_specific_notes"):
            val = parsed.get(attr)
            if isinstance(val, list) and val:
                setattr(report.crop_protection_and_prevention, attr, [str(x).strip() for x in val if str(x).strip()][:6])

        # STRICT CHEMICAL TREATMENT SAFETY GATE:
        allowed_refs = {r["source_reference"].lower() for r in references if r.get("source_reference")}
        if not references:
            report.crop_protection_and_prevention.safe_chemical_recommendations = []
        else:
            raw_chems = parsed.get("safe_chemical_recommendations")
            safe_chems: list[SafeChemicalRecommendation] = []
            if isinstance(raw_chems, list):
                for item in raw_chems:
                    if not isinstance(item, dict):
                        continue
                    src_ref = str(item.get("source_reference") or "").strip()
                    if src_ref and src_ref.lower() in allowed_refs:
                        safe_chems.append(
                            SafeChemicalRecommendation(
                                product_or_active_ingredient=str(item.get("product_or_active_ingredient") or "").strip(),
                                target_condition=str(item.get("target_condition") or "").strip(),
                                verified_guidance_summary=str(item.get("verified_guidance_summary") or "").strip(),
                                source_name=str(item.get("source_name") or "Verified Reference").strip(),
                                source_reference=src_ref,
                                applicable_crop=item.get("applicable_crop"),
                                region=item.get("region"),
                                last_verified_date=item.get("last_verified_date"),
                            )
                        )
            report.crop_protection_and_prevention.safe_chemical_recommendations = safe_chems

        if isinstance(parsed.get("chemical_treatment_notice"), str) and parsed["chemical_treatment_notice"].strip():
            # Always keep verified requirement clear if no verified chemical items survived filtering
            if report.crop_protection_and_prevention.safe_chemical_recommendations:
                report.crop_protection_and_prevention.chemical_treatment_notice = parsed["chemical_treatment_notice"].strip()

        raw_plan = parsed.get("seven_day_action_plan")
        if isinstance(raw_plan, list) and len(raw_plan) >= 3:
            cleaned_plan: list[ActionPlanPhase] = []
            for p in raw_plan[:4]:
                if isinstance(p, dict) and p.get("day_range") and p.get("title"):
                    cleaned_plan.append(
                        ActionPlanPhase(
                            day_range=str(p["day_range"]).strip(),
                            title=str(p["title"]).strip(),
                            tasks=[str(t).strip() for t in (p.get("tasks") or []) if str(t).strip()][:5],
                            monitoring_focus=str(p.get("monitoring_focus") or "").strip() or "Inspect symptom changes.",
                        )
                    )
            if cleaned_plan:
                report.seven_day_action_plan = cleaned_plan

        raw_expert = parsed.get("when_to_seek_expert_help")
        if isinstance(raw_expert, list) and raw_expert:
            report.when_to_seek_expert_help = [str(x).strip() for x in raw_expert if str(x).strip()][:6]

        report.seven_day_plan_note = _SEVEN_DAY_NOTES[language]
        report.sources_and_disclaimer.disclaimer = _DISCLAIMERS[language]
        return report

    def generate_report(
        self,
        farmer_id: str,
        assessment_id: str,
        crop_name: str | None = None,
        farmer_location: str | None = None,
        farmer_symptoms: str | None = None,
        previous_assessment_id: str | None = None,
        language: str = "en",
        regenerate: bool = False,
    ) -> dict[str, Any]:
        lang = _normalize_language(language)
        current_row = self.supabase_service.get_assessment_for_owner(assessment_id, farmer_id)

        effective_location = (farmer_location or current_row.get("farmer_location") or "").strip() or None
        effective_symptoms = (farmer_symptoms or current_row.get("farmer_symptoms") or "").strip() or None
        effective_prev_id = previous_assessment_id or current_row.get("previous_assessment_id")

        # Return cached report if present and no regeneration or context change requested
        if not regenerate and not previous_assessment_id and not farmer_location and not farmer_symptoms:
            existing = self._load_saved_report(farmer_id=farmer_id, assessment_id=assessment_id, language=lang)
            if existing is not None:
                return existing

        followup: FollowUpComparisonSummary | None = None
        if effective_prev_id and str(effective_prev_id) != str(assessment_id):
            prev_row = self.supabase_service.get_assessment_for_owner(str(effective_prev_id), farmer_id)
            followup = compute_followup_comparison(prev_row, current_row, language=lang)

        ma = current_row.get("model_a_result") or None
        mb = current_row.get("model_b_result") or None
        mc = current_row.get("model_c_result") or None

        declared_crop = (crop_name or current_row.get("crop_name") or "").strip() or None
        vision_crop = (ma or {}).get("predicted_crop")
        if declared_crop:
            resolved_crop = declared_crop
            crop_source = "farmer_declared"
        elif vision_crop:
            resolved_crop = str(vision_crop)
            crop_source = "model_a_vision"
        else:
            resolved_crop = None
            crop_source = "unidentified"

        condition_terms = []
        if ma and ma.get("predicted_condition"):
            condition_terms.append(_fmt_label(ma["predicted_condition"]))
        if mb and mb.get("damage_label"):
            condition_terms.append(str(mb["damage_label"]))
        if mc and (mc.get("drought") or {}).get("predicted_drought"):
            condition_terms.append("drought water stress")
        query_condition = " ".join(condition_terms).strip() or None

        references, docs_count = self.agri_knowledge_service.retrieve_guidance(
            crop_name=resolved_crop,
            condition_name=query_condition,
            extra_context=effective_symptoms,
        )

        baseline = self._build_fallback_report(
            assessment_row=current_row,
            crop_name=resolved_crop,
            crop_source=crop_source,
            farmer_location=effective_location,
            farmer_symptoms=effective_symptoms,
            references=references,
            docs_count=docs_count,
            followup=followup,
            language=lang,
        )

        generation_mode = "structured_fallback"
        model_used = "structured-fallback"
        if self.settings.is_gemini_configured or self._genai_client is not None:
            try:
                report = self._call_gemini_structured(
                    assessment_row=current_row,
                    crop_name=resolved_crop,
                    farmer_location=effective_location,
                    farmer_symptoms=effective_symptoms,
                    references=references,
                    followup=followup,
                    baseline=baseline,
                    language=lang,
                )
                generation_mode = "gemini_grounded"
                model_used = self.settings.gemini_model
            except Exception as exc:
                logger.warning("Gemini Crop Doctor generation failed gracefully, using fallback: %s", exc)
                report = baseline
                model_used = "structured-fallback-after-gemini-error"
        else:
            report = baseline

        report_dict = report.model_dump()
        followup_dict = followup.model_dump() if followup else None
        refs_dict = [r.model_dump() for r in report.sources_and_disclaimer.retrieved_references]

        saved_meta = self._persist_report(
            farmer_id=farmer_id,
            assessment_id=assessment_id,
            previous_assessment_id=str(effective_prev_id) if effective_prev_id else None,
            language=lang,
            farmer_location=effective_location,
            farmer_symptoms=effective_symptoms,
            report_payload=report_dict,
            followup_comparison=followup_dict,
            retrieved_references=refs_dict,
            verified_guidance_available=bool(references),
            generation_mode=generation_mode,
            model_used=model_used,
        )

        return {
            "report_id": saved_meta.get("report_id"),
            "assessment_id": assessment_id,
            "previous_assessment_id": str(effective_prev_id) if effective_prev_id else None,
            "language": lang,
            "farmer_location": effective_location,
            "farmer_symptoms": effective_symptoms,
            "verified_guidance_available": bool(references),
            "generation_mode": generation_mode,
            "model_used": model_used,
            "persisted": saved_meta["persisted"],
            "persistence_note": saved_meta.get("persistence_note"),
            "report": report_dict,
            "followup_comparison": followup_dict,
            "created_at": saved_meta.get("created_at"),
            "updated_at": saved_meta.get("updated_at"),
        }

    def _load_saved_report(
        self,
        farmer_id: str,
        assessment_id: str,
        language: str = "en",
    ) -> dict[str, Any] | None:
        try:
            sb = self.supabase_service._get_client()
            resp = (
                sb.table("crop_doctor_reports")
                .select("*")
                .eq("assessment_id", assessment_id)
                .eq("farmer_id", farmer_id)
                .eq("language", _normalize_language(language))
                .maybe_single()
                .execute()
            )
            row = getattr(resp, "data", None)
            if not row:
                return None
            return {
                "report_id": row.get("id"),
                "assessment_id": row.get("assessment_id"),
                "previous_assessment_id": row.get("previous_assessment_id"),
                "language": row.get("language") or language,
                "farmer_location": row.get("farmer_location"),
                "farmer_symptoms": row.get("farmer_symptoms"),
                "verified_guidance_available": bool(row.get("verified_guidance_available")),
                "generation_mode": row.get("generation_mode") or "gemini_grounded",
                "model_used": row.get("model_used") or self.settings.gemini_model,
                "persisted": True,
                "persistence_note": None,
                "report": row["report_payload"],
                "followup_comparison": row.get("followup_comparison"),
                "created_at": row.get("created_at"),
                "updated_at": row.get("updated_at"),
            }
        except SupabaseNotConfiguredError:
            return None
        except Exception:
            return None

    def get_saved_report_for_owner(
        self,
        farmer_id: str,
        assessment_id: str,
        language: str = "en",
    ) -> dict[str, Any] | None:
        # Always verify assessment ownership cleanly first (raises LookupError / PermissionError)
        self.supabase_service.get_assessment_for_owner(assessment_id, farmer_id)
        return self._load_saved_report(farmer_id=farmer_id, assessment_id=assessment_id, language=language)

    def _persist_report(
        self,
        farmer_id: str,
        assessment_id: str,
        previous_assessment_id: str | None,
        language: str,
        farmer_location: str | None,
        farmer_symptoms: str | None,
        report_payload: dict[str, Any],
        followup_comparison: dict[str, Any] | None,
        retrieved_references: list[dict[str, Any]],
        verified_guidance_available: bool,
        generation_mode: str,
        model_used: str,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        try:
            sb = self.supabase_service._get_client()
            resp = (
                sb.table("crop_doctor_reports")
                .upsert(
                    {
                        "assessment_id": assessment_id,
                        "farmer_id": farmer_id,
                        "previous_assessment_id": previous_assessment_id,
                        "language": language,
                        "farmer_location": farmer_location,
                        "farmer_symptoms": farmer_symptoms,
                        "report_payload": report_payload,
                        "followup_comparison": followup_comparison,
                        "retrieved_references": retrieved_references,
                        "verified_guidance_available": verified_guidance_available,
                        "generation_mode": generation_mode,
                        "model_used": model_used,
                        "updated_at": now,
                    },
                    on_conflict="assessment_id,language",
                )
                .execute()
            )
            rows = getattr(resp, "data", None) or []
            row = rows[0] if rows else {}
            return {
                "report_id": row.get("id") or str(uuid.uuid4()),
                "persisted": True,
                "persistence_note": None,
                "created_at": row.get("created_at") or now,
                "updated_at": row.get("updated_at") or now,
            }
        except SupabaseNotConfiguredError:
            return {
                "report_id": None,
                "persisted": False,
                "persistence_note": "Supabase is not configured; report generated in session without DB persistence.",
                "created_at": now,
                "updated_at": now,
            }
        except Exception as exc:
            logger.warning("Could not persist crop_doctor_reports row: %s", exc)
            return {
                "report_id": None,
                "persisted": False,
                "persistence_note": "Run supabase/migrations/005_crop_doctor_and_agri_rag.sql to save AI Crop Doctor reports to history.",
                "created_at": now,
                "updated_at": now,
            }


_doctor_singleton: CropDoctorService | None = None
_doctor_lock = threading.Lock()


def get_crop_doctor_service() -> CropDoctorService:
    global _doctor_singleton
    with _doctor_lock:
        if _doctor_singleton is None:
            _doctor_singleton = CropDoctorService()
        return _doctor_singleton
