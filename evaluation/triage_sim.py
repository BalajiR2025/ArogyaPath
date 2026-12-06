"""Deterministic simulated LLM responder strictly for offline evaluation dry-runs/tests."""

import json
import re

from pydantic import BaseModel

from app.llm.base import LLMProvider, TModel
from app.triage.keywords import match_keywords
from app.triage.loader import load_ontology
from app.triage.normalise import normalise_with_lexicon


class SimulatedEvalLLMProvider(LLMProvider):
    """Deterministic LLMProvider used only when offline simulation is explicitly requested."""

    provider_name = "simulated"

    def __init__(self, *, model: str = "eval-sim-v1") -> None:
        super().__init__(temperature=0.0, max_retries=0)
        self.model = model

    @staticmethod
    def _extract_block(prompt: str, start_marker: str, end_marker: str) -> str:
        if start_marker not in prompt or end_marker not in prompt:
            return prompt
        after = prompt.split(start_marker, 1)[1]
        return after.split(end_marker, 1)[0].strip()

    def _call_raw(self, prompt: str, schema: type[TModel], timeout: float) -> str:
        name = schema.__name__
        user_text = self._extract_block(prompt, "<<<USER_TEXT>>>", "<<<END_USER_TEXT>>>")

        if name == "ZeroShotTriageOutput":
            is_guideline = "clinical urgency guidelines:" in prompt.lower()
            norm_text, _, _ = normalise_with_lexicon(user_text)
            kw = match_keywords(norm_text if is_guideline else user_text)
            # Zero-shot S0 does not expand Tanglish lexicon and is conservative/noisy on vague negations
            lowered = user_text.lower()
            if not is_guideline and ("illai" in lowered or "irukku" in lowered or "varuthu" in lowered):
                # Simulate zero-shot LLM struggling slightly on Romanised Tamil
                if "chest" in lowered or "snake" in lowered or "bleeding" in lowered:
                    lvl = "RED"
                elif "rathapokku" in lowered or "valippu" in lowered:
                    lvl = "AMBER"
                else:
                    lvl = "AMBER"
            elif kw.level.value == "RED":
                lvl = "RED"
            elif kw.level.value == "AMBER":
                lvl = "AMBER"
            else:
                lvl = "GREEN"
            return json.dumps({"level": lvl, "reason": "Simulated classification"})

        if name == "LLMNormalisationResponse":
            norm_text, _, _ = normalise_with_lexicon(user_text)
            return json.dumps({"normalised_text": norm_text, "token_mappings": {}})

        if name == "LLMExtractionSchema":
            kw = match_keywords(user_text)
            valid_ids = {item.id for item in load_ontology().items}
            lowered = user_text.lower()
            symptoms: list[dict[str, str]] = []
            for sid in kw.present_symptoms:
                if sid in valid_ids:
                    symptoms.append({"id": sid, "state": "present"})
            for sid in kw.absent_symptoms:
                if sid in valid_ids:
                    symptoms.append({"id": sid, "state": "absent"})

            # Map additional descriptive cues when normalised English words are present
            cue_map = [
                ("chest pain", "chest_pain"),
                ("face droop", "face_droop"),
                ("slurred speech", "slurred_speech"),
                ("snake", "snake_bite"),
                ("pesticide", "poison_ingestion"),
                ("fits", "seizures"),
                ("vaginal bleeding", "vaginal_bleeding_pregnancy"),
                ("heavy bleeding", "severe_bleeding"),
                ("lips swelling", "anaphylaxis_swelling"),
                ("throat swelling", "anaphylaxis_swelling"),
                ("lips turning blue", "cyanosis"),
                ("vomiting bright red blood", "vomiting_blood"),
                ("dog bite", "animal_bite"),
                ("high fever", "high_fever"),
                ("watery diarrhea", "diarrhea"),
                ("repeated vomiting", "persistent_vomiting"),
                ("dizzy", "dizziness"),
                ("runny nose", "runny_nose"),
                ("mild cough", "mild_cough"),
            ]
            seen = {s["id"] for s in symptoms}
            for phrase, sid in cue_map:
                if phrase in lowered and sid in valid_ids and sid not in seen:
                    neg_hit = re.search(rf"\b(?:no|without|denies)\s+{re.escape(phrase)}\b", lowered)
                    symptoms.append({"id": sid, "state": "absent" if neg_hit else "present"})
                    seen.add(sid)

            sev = "unknown"
            if any(w in lowered for w in ("severe", "crushing", "heavy", "unresponsive")):
                sev = "severe"
            elif any(w in lowered for w in ("mild", "runny nose", "sore throat")):
                sev = "mild"
            elif any(w in lowered for w in ("fever", "vomiting", "moderate", "dog bite")):
                sev = "moderate"
            return json.dumps(
                {
                    "symptoms": symptoms,
                    "duration_hours": None,
                    "severity": sev,
                    "unmapped": [],
                }
            )

        if name == "LLMEscalationSchema":
            return json.dumps({"missed_danger_signs": []})

        if name == "LLMRagOutput":
            chunks_block = self._extract_block(prompt, "<<<CHUNKS>>>", "<<<END_CHUNKS>>>")
            q_block = self._extract_block(prompt, "<<<QUESTION>>>", "<<<END_QUESTION>>>")
            lang_match = re.search(r"Requested response language:\s*(en|ta)", prompt)
            lang = lang_match.group(1) if lang_match else "en"
            # Pick highest-lexical-overlap chunk among retrieved blocks
            blocks = [b.strip() for b in chunks_block.split("[chunk_id=") if b.strip()]
            q_tokens = set(re.findall(r"[\w\u0B80-\u0BFF]+", q_block.lower()))
            best_cid = ""
            best_body = ""
            best_overlap = -1
            for blk in blocks:
                cid = blk.split(" ", 1)[0].split("|", 1)[0].strip()
                body = blk.split("]\n", 1)[1] if "]\n" in blk else blk
                b_tokens = set(re.findall(r"[\w\u0B80-\u0BFF]+", body.lower()))
                overlap = len(q_tokens & b_tokens)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_cid = cid
                    best_body = body
            # Refuse out-of-corpus queries when overlap is very weak
            if not best_cid or best_overlap < 2:
                return json.dumps({"supported": False, "answer": "", "used_chunk_ids": []})
            snippet = best_body.splitlines()[-1].strip()
            prefix = "ஆவணத் தகவல்: " if lang == "ta" else "Per official guide: "
            return json.dumps(
                {
                    "supported": True,
                    "answer": f"{prefix}{snippet}",
                    "used_chunk_ids": [best_cid],
                }
            )

        raise ValueError(f"Unsupported schema in SimulatedEvalLLMProvider: {name}")
