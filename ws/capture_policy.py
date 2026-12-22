"""Conservative recognition of unverified task commitments and attempted approaches.

Shape, not the presence of a decision keyword, is the input evidence.
Do not turn transcript prose into authoritative task state.
"""
import re
# Reject non-assertions before checking forms of explicit task commitment.
NONASSERT = re.compile(r"^(?:what|how|why|when|where|which|who|can|could|would|should|must|do|does|did|is|are|have|has)\b[^.]*\?$|^(?:maybe|perhaps|if|what if|in theory|imagine|as a hypothetical|let's pretend|before we decide|question:)\b", re.I)
NONCURRENT = re.compile(r"\b(?:have not|has not|am not|not yet|haven't|hasn't) (?:decided|settled|chosen)\b|\b(?:might|could|would)\b[^.!?]*\b(?:after|if|later|first|compare|discuss|measure)\b|\b(?:documentation|example|log|readme|blog|error message|customer) (?:says?|said|suggested|describes)\b|\b(?:another unrelated project|hypothetical|for illustration|as an illustration|not as our decision)\b", re.I)
# A directive's verb/structure is the evidence of a commitment; never infer requirements from a cue anywhere in a sentence.
ACTION = r"(?:use|keep|preserve|retain|avoid|skip|add|remove|make|store|validate|touch|retry|run|ship|change|edit|name|print|leak|rebuild|rename|match|stay|return|replace|maintain|implement|support|allow|block|lock|write|read|delete|send|save|test|check|have|take|paste|log|capture|record)\b"
DIRECT = re.compile(r"^(?:please\s+)?(?:(?:do not|don't|never|always|only)\s+)*"+ACTION,re.I)
EXPLICIT = re.compile(r"^(?:decision|decided)\s*:|^we\s+(?:(?:decided|agreed)\s*(?::|to\s+"+ACTION+r")|settled on\b|are sticking with\b)|^let's\s+(?:use|go with)\b|^go with\b|^no,\s*(?:not\s+|keep\s+)|^yes,\s*(?:the|a)\s+[^?]+\bwith\b|^i(?:'d rather (?:have|use|keep)| prefer)\b",re.I)
MODAL = re.compile(r"^(?:(?:we|i)\s+(?:must|have to|should|will)\s+(?:not\s+)?"+ACTION+r"|[^?.!]{2,100}\s+(?:must|has to|have to|should)\s+(?:not\s+)?"+ACTION+r")",re.I)
SOCIAL = re.compile(r"^(?:never mind|do not worry|don't worry|please keep (?:talking|explaining)|please show|i (?:always|only|never)\b|i decided\b)|\b(?:before my next meeting|before lunch|late reply|my spelling|my coffee|that joke|for illustration|show me|next question|this to the notes)\b",re.I)
CORR = re.compile(r'^(?:Correction(?: [^:\n]{1,100})?:\s*|Actually(?:,\s*|\s+))', re.I)
def selected(clause):
    """Accept explicit task-shaped statements, not merely a cue somewhere in prose."""
    s = clause.strip()
    if not s or s.endswith('?') or NONASSERT.search(s) or NONCURRENT.search(s) or SOCIAL.search(s) or re.search(r'\bsession\b', s, re.I):
        return False
    s = re.sub(r'^(?:but\s+|also:\s*)', '', s, flags=re.I)
    correction = CORR.match(s)
    if correction:
        if re.search(r'\b(?:spelling|joke)\b', s[:correction.end()], re.I):
            return False
        if s.casefold().startswith('correction'):
            return True
        s = s[correction.end():].strip()
    # A declared numbered decision list is a single commitment followed by separately bounded items.
    if re.search(r'\b(?:decided|decisions)\b[^.!?]{0,200}:\s*\(1\)\s+', s, re.I):
        return True
    return bool(DIRECT.match(s) or EXPLICIT.match(s) or MODAL.match(s) or re.match(r'^only\s+\w', s, re.I))

# An explicitly attempted approach with a reported outcome; no prognoses, questions, quoted examples.
_FAILURE = re.compile(r"^(?:i (?:tried|switched to)|tried)\b[^.!?]{1,200}\b(?:failed|deadlocked|produced duplicate|wrote .* twice|did not work)\b|^(?:the|our)\s+[^.!?]{1,100}\b(?:approach|loop|callback|strategy|attempt)\b[^.!?]{0,100}\b(?:failed|deadlocked|produced duplicate|wrote [^.!?]{1,100} twice|did not work)\b", re.I)
_HYP_FAILURE = re.compile(r"\b(?:might|could|would|hypothetical|imagine|not tried|did not (?:try|run|test)|documentation|example|if we|if a)\b|\b(?:never|not|hasn't|haven't|didn't)\s+(?:actually\s+)?(?:failed|deadlocked|produced duplicate|fail|deadlock)\b|\b(?:guide|article|report|log)\s+(?:says?|describes?|reports?)\b", re.I)

def rejected(text):
    """Return one bounded, literal reported failed approach; the caller redacts and labels it."""
    for sentence in reversed(re.split(r'(?<=[.!?])\s+|\n+', text)):
        sentence = sentence.strip()
        if sentence and len(sentence.split()) <= 32 and not sentence.endswith('?') and not _HYP_FAILURE.search(sentence) and _FAILURE.match(sentence):
            return sentence
    return ''
