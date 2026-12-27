# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""The sealed core's Chinese FP veto is shown in English to English users."""
import contextvars

from backend import output_lang
from backend.investigate import localize_fp_veto


def _run(lang, reason):
    def go():
        output_lang.set_for_request(lang)
        return localize_fp_veto({"false_positive_reason": reason})["false_positive_reason"]
    return contextvars.Context().run(go)


def test_veto_with_model_reason_in_english():
    out = _run("en", "【已否决】模型判 FP（scanner noise），但存在冲突证据：ssh login from 91.240.118.66")
    assert out == ("[Overruled] The model called this a false positive (scanner noise), "
                   "but there is conflicting evidence: ssh login from 91.240.118.66")


def test_bare_veto_in_english():
    assert _run("en", "【已否决】存在与 FP 冲突的证据：x") == "[Overruled] Evidence conflicts with a false positive: x"


def test_chinese_and_other_reasons_untouched():
    zh = "【已否决】存在与 FP 冲突的证据：x"
    assert _run("zh", zh) == zh
    assert _run("en", "Benign admin activity") == "Benign admin activity"
