"""Transparent token overlap and claim-ledger metrics for cRAG QA evaluation."""
from collections import Counter
from decimal import Decimal
from math import ceil
from statistics import mean
import re
import unicodedata

TOKEN=re.compile(r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?|[a-z]+(?:'[a-z]+)?|[$€£%]|[\u3400-\u9fff]",re.I)
CITATION=re.compile(r'\[(?:S|A)\d+\]')
LABELS={'supported','unsupported','contradicted'}

def tokens(text):
    text=unicodedata.normalize('NFKC',CITATION.sub('',text)).casefold().replace('’',"'")
    result=[]
    for value in TOKEN.findall(text):
        if re.fullmatch(r'[+-]?\d[\d,.]*',value):
            number=Decimal(value.replace(',',''));value=format(number.normalize(),'f') if number else '0'
        result.append(value)
    return result

def answer_scores(prediction,references):
    if not references:raise ValueError('At least one reference answer is required')
    predicted=tokens(prediction);scores=[]
    for index,reference in enumerate(references):
        expected=tokens(reference);tp=sum((Counter(predicted)&Counter(expected)).values())
        fp=len(predicted)-tp;fn=len(expected)-tp
        precision=tp/len(predicted) if predicted else 0.0
        recall=tp/len(expected) if expected else 0.0
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
        scores.append(dict(precision=precision,recall=recall,f1=f1,tp=tp,fp=fp,fn=fn,
                           prediction_tokens=len(predicted),reference_tokens=len(expected),reference_index=index))
    return max(scores,key=lambda row:row['f1'])

def macro_scores(rows):
    return {'questions':len(rows),**{key:mean(r[key] for r in rows) if rows else None for key in ('precision','recall','f1')}}

def percentile(values,p):
    if not 0<p<=1:raise ValueError('Percentile must be in (0,1]')
    values=sorted(values)
    return values[max(0,ceil(p*len(values))-1)] if values else None

def normalized(text):return ' '.join(text.split())

def validate_annotation(case,annotation):
    claims=annotation.get('claims')
    if not isinstance(claims,list):raise ValueError('Missing claim ledger')
    if not claims and not annotation.get('no_claim_reason'):raise ValueError('Explain refusal/empty/nonfactual answer')
    sources={s['label']:normalized(s['text']) for s in case['sources']}
    if case.get('question'):sources['Q']=normalized(case['question'])
    for claim in claims:
        if claim.get('label') not in LABELS:raise ValueError('Unresolved claims cannot be scored as supported')
        if not claim.get('claim') or not claim.get('reason'):raise ValueError('Each claim needs its assertion and decision reason')
        if not claim.get('span') or normalized(claim['span']) not in normalized(case['answer']):raise ValueError('Claim span is not in generated answer')
        evidence=claim.get('evidence',[])
        if claim['label'] in ('supported','contradicted') and not evidence:raise ValueError('A supported/contradicted claim needs visible evidence')
        for quote in evidence:
            if quote.get('source') not in sources or not quote.get('quote') or normalized(quote['quote']) not in sources[quote['source']]:
                raise ValueError('Evidence quote is not in actual model-visible context')
    return annotation

def hallucination_summary(annotations):
    counts=Counter();no_claims=0;excluded=Counter();scored=0;pending=0
    for annotation in annotations:
        if annotation.get('status')=='pending':
            if annotation.get('claims') or not annotation.get('pending_reason'):raise ValueError('Pending case needs a reason and no scored claims')
            pending+=1;continue
        if annotation.get('status')=='excluded':
            if annotation.get('claims') or not annotation.get('exclusion_reason'):raise ValueError('Excluded ledgers need a reason and no scored claims')
            excluded[annotation['exclusion_reason']]+=1;continue
        scored+=1
        if not annotation['claims']:no_claims+=1
        for claim in annotation['claims']:
            if claim.get('label') not in LABELS:raise ValueError('Unresolved claims require adjudication')
            counts[claim['label']]+=1
    total=sum(counts.values());bad=counts['unsupported']+counts['contradicted']
    return dict(total_claims=total,supported_claims=counts['supported'],unsupported_claims=counts['unsupported'],
                contradicted_claims=counts['contradicted'],hallucinated_claims=bad,
                hallucination_rate=bad/total if total else None,cases_without_verifiable_claims=no_claims,
                annotated_cases=len(annotations)-pending,total_cases=len(annotations),pending_cases=pending,scored_cases=scored,excluded_cases=sum(excluded.values()),excluded_reasons=dict(excluded),
                claim_review_coverage=scored/len(annotations) if annotations else 0)
