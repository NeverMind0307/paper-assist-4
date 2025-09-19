import json, os, time, uuid, difflib
from docx import Document
import requests

def load_presets(path="presets.json"):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    # default fallback
    return {
        "models": {
            "model1": {"url": "", "headers": {}},
            "model2": {"url": "", "headers": {}}
        },
        "prompts": {
            "prompt1": "You are Model1. Segment the introduction into labeled steps. Output JSON.",
            "prompt2": "You are Model2. Given Model1 output and original paper, detect which of the 19 errors are present and locate them. Output JSON.",
            "recheck_template": "Please check whether the following edited paper has fixed the error: {{ERROR}}. Answer with JSON like {\"fixed\": true/false, \"comment\":\"...\"}."
        },
        "error_list": [f"Error {i+1}" for i in range(19)]
    }

def ensure_dir(path):
    os.makedirs(path, exist_ok=True)

def timestamp():
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())

def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def extract_text_from_upload(uploaded_file):
    # uploaded_file is a Streamlit UploadedFile-like object; we detect by filename
    name = getattr(uploaded_file, "name", "uploaded.txt")
    lower = name.lower()
    if lower.endswith(".txt"):
        content = uploaded_file.getvalue().decode("utf-8", errors="ignore")
        return content
    if lower.endswith(".docx"):
        # save to a temp path and read with python-docx
        tmp = f"/tmp/{uuid.uuid4().hex}_{name}"
        with open(tmp, "wb") as f:
            f.write(uploaded_file.getbuffer())
        doc = Document(tmp)
        paragraphs = [p.text for p in doc.paragraphs]
        return "\\n".join(paragraphs)
    # fallback
    return uploaded_file.getvalue().decode("utf-8", errors="ignore")

def call_model_api(url, input_text, headers=None, timeout=60):
    """
    Generic POST wrapper to call a user-provided model endpoint.
    The endpoint is expected to accept JSON {\"input\": "..."} and return JSON.
    If url is empty, returns a mock response for testing.
    """
    if not url:
        # mock response: echo input and create a simple JSON structure
        return {
            "mock": True,
            "text": input_text[:1000],
            "error_analysis": {
                # create placeholder per 19 errors
            }
        }
    payload = {"input": input_text}
    hdrs = headers or {"Content-Type": "application/json"}
    r = requests.post(url, json=payload, headers=hdrs, timeout=timeout)
    r.raise_for_status()
    # try to parse json; if not, return text
    try:
        return r.json()
    except Exception:
        return {"text": r.text}

def compute_word_level_edit_ops(orig, edited):
    """
    Compute approximate word-level insertions, deletions, replacements between orig and edited.
    Returns dict: {insertions: n, deletions: n, replacements: n, ops: [..]}
    """
    o_words = orig.split()
    e_words = edited.split()
    sm = difflib.SequenceMatcher(None, o_words, e_words)
    insertions = deletions = replacements = 0
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        ops.append({"tag": tag, "o_idx": (i1,i2), "e_idx": (j1,j2),
                    "o_text": " ".join(o_words[i1:i2]), "e_text": " ".join(e_words[j1:j2])})
        if tag == "insert":
            insertions += (j2-j1)
        elif tag == "delete":
            deletions += (i2-i1)
        elif tag == "replace":
            replacements += max(i2-i1, j2-j1)
    return {"insertions": insertions, "deletions": deletions, "replacements": replacements, "ops": ops}
