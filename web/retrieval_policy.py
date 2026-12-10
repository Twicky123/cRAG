"""Conservative skip policy: ambiguity always retrieves."""
import re

GREETING=re.compile(r'(?:hi|hello|hey|good (?:morning|afternoon|evening)|你好|您好|哈囉|嗨|早安|午安|晚安)[!！.。?？\s]*',re.I)
LANGUAGE=r'(?:English|Chinese|Traditional Chinese|Simplified Chinese|French|German|Japanese|Korean|Spanish|Italian|Portuguese|Russian|Arabic|英文|英語|中文|繁體中文|簡體中文|日文|日語|韓文|法文|德文|西班牙文)'
TRANSLATION=re.compile(r'(?:please\s+)?translate(?:\s+(?:this|the following)(?:\s+(?:text|sentence|paragraph))?)?\s+(?:into|to)\s+'+LANGUAGE+r'\s*[:：]\s*\S[\s\S]*',re.I)
ZH_TRANSLATION=re.compile(r'(?:請|请)?(?:幫我|帮我)?(?:將|将|把)?(?:以下|下列|這段|这段|這句|这句)?(?:內容|内容|文字|句子|文章|文本)?翻譯(?:成|為|为)'+LANGUAGE+r'\s*[:：]\s*\S[\s\S]*',re.I)

MIXED_ACTION=re.compile(r'\b(?:and|also|then)\s+(?:explain|calculate|find|search|answer|tell|compare)\b|(?:並且|並|另外|再|接著)(?:幫我)?(?:查詢|查找|計算|解釋|說明|比較)',re.I)

def skip_retrieval(question):
    text=question.strip()
    if MIXED_ACTION.search(text):return False
    return bool(GREETING.fullmatch(text) or TRANSLATION.fullmatch(text) or ZH_TRANSLATION.fullmatch(text))
