"""Offline passage search and stable, locally resolvable citations."""

import re
import sqlite3
import unicodedata
from collections import Counter

from .catalog import digest, require
from .vault_model import ModelUnavailable, unit_vector


TERMS = re.compile(r'[^\W_]+',re.UNICODE)


def _terms(text):
    return list(dict.fromkeys(TERMS.findall(unicodedata.normalize('NFC',text).casefold())))


def citation(pin,source,passage):
    return {'snapshot':pin,'source_id':source['id'],'version':source['version'],
            'locator':passage['locator'],'source_sha256':source['sha256'],
            'kind':source.get('kind','guidance'),'license':source['license'],
            'attribution':source['attribution']}


def resolve_citation(vault, reference, *, public_only=False):
    require(isinstance(reference,dict),'Expected a citation')
    doc=vault.read(reference['source_id'],reference['snapshot'])
    require(not public_only or doc['manifest']['visibility']=='public','Citation is private')
    require(doc['manifest']['sha256']==reference['source_sha256']
            and doc['manifest']['version']==reference['version'],'Citation provenance mismatch')
    section=next((row for row in doc['passages'] if row['locator']==reference['locator']),None)
    require(section is not None,'Cited section is unavailable')
    return {'citation':citation(doc['snapshot'],doc['manifest'],section),**section}


def _eligible(vault,pin,filters):
    sources=[source for source in pin['sources']
             if all(value is None or value==source.get(field) for field,value in filters.items())]
    for doc in vault.documents(pin,sources):
        source=doc['manifest']
        for index,passage in enumerate(doc['passages']):
            yield {'citation':citation(pin['id'],source,passage),
                   'index_key':(source['passages_sha256'],index),**passage}


def _rank_vault(vault, passages, terms, limit):
    checksums={row['index_key'][0] for row in passages}
    expression=' AND '.join('"'+term+'"' for term in terms)
    ranked=vault.search_index(checksums,expression)
    if ranked is None:
        return _rank(passages,terms,limit)
    keys={tuple(row) for row in ranked}
    matches=[]
    wanted=set(terms)
    for index,row in enumerate(passages):
        if row['index_key'] in keys:
            heading=set(_terms(row['heading']))
            counts=Counter(TERMS.findall(unicodedata.normalize('NFC',row['text']).casefold()))
            matches.append((-len(wanted&heading),-sum(min(counts[term],5) for term in terms),index))
    return [index for _,_,index in sorted(matches)[:limit]],'sqlite-fts5-persisted'


def _rank(passages,terms,limit):
    db=sqlite3.connect(':memory:')
    try:
        try:
            db.execute('CREATE VIRTUAL TABLE search USING fts5(heading,body)')
        except sqlite3.OperationalError as error:
            if 'no such module' not in str(error):
                raise
            matches=[]
            wanted=set(terms)
            for idx,row in enumerate(passages):
                heading=set(_terms(row['heading']))
                body=set(_terms(row['text']))
                if wanted <= heading|body:
                    matches.append((-len(wanted & heading),idx))
            return [idx for _,idx in sorted(matches)[:limit]],'portable-lexical'
        db.executemany('INSERT INTO search(rowid,heading,body) VALUES (?,?,?)',
                       ((idx,row['heading'],row['text']) for idx,row in enumerate(passages,1)))
        expression=' AND '.join('"'+term+'"' for term in terms)
        matches=db.execute('SELECT rowid FROM search WHERE search MATCH ? '
                           'ORDER BY bm25(search, 2.0, 1.0), rowid LIMIT ?', (expression,limit))
        return [row[0]-1 for row in matches],'sqlite-fts5'
    finally:
        db.close()


def _hybrid(vault, model, query, passages, lexical, limit):
    texts=[(row['heading']+'\n'+row['text'])[:2000] for row in passages]
    unique={digest(value):value for value in texts}
    if len(unique)>256:
        raise ModelUnavailable('Optional semantic search is limited to 256 unique passages per query')
    keys=list(unique)
    vectors=vault.embeddings(model.metadata,keys)
    missing=[key for key in keys if key not in vectors]
    query_vector=model.embed([query])[0]
    fresh={}
    for offset in range(0,len(missing),16):
        batch=missing[offset:offset+16]
        fresh.update(zip(batch,model.embed([unique[key] for key in batch]),strict=True))
    vectors.update(fresh)
    vectors={key:unit_vector(value) for key,value in vectors.items()}
    if any(len(value)!=len(query_vector) for value in vectors.values()):
        raise ModelUnavailable('Stored embedding dimensions differ from the selected local model')
    if fresh:
        vault.store_embeddings(model.metadata,fresh)
    lexical_rank={idx:rank for rank,idx in enumerate(lexical,1)}
    authorities={'normative':0.02,'guidance':0.01,'benchmark':0.01}
    ranked=[]
    for idx,text in enumerate(texts):
        vector=vectors[digest(text)]
        cosine=sum(a*b for a,b in zip(query_vector,vector,strict=True))
        if cosine>=0.25 or idx in lexical_rank:
            score=cosine+1/lexical_rank[idx] if idx in lexical_rank else cosine
            score+=authorities.get(passages[idx]['citation']['kind'],0)
            ranked.append((-score,idx))
    return [idx for _,idx in sorted(ranked)[:limit]]


def search_passages(vault, query, *, pack='core', snapshot=None, language=None, version=None,
                    domain=None, limit=8, budget=8000, public_only=False, model=None, ranking='hybrid'):
    require(isinstance(query,str) and 0<len(query)<=500,'Search requires a bounded query')
    require(type(limit) is int and 1<=limit<=30 and type(budget) is int and 100<=budget<=30000,
            'Invalid search limit or context budget')
    require(ranking in ('lexical','semantic','hybrid'),'Unknown ranking method')
    terms=_terms(query)
    require(0<len(terms)<=30,'Query must contain 1 to 30 words')
    pin=vault.snapshot(snapshot,pack=pack)
    filters={'language':language,'version':version,'domain':domain,
             'visibility':'public' if public_only else None}
    passages=list(_eligible(vault,pin,filters))
    indices,engine=_rank_vault(vault,passages,terms,limit)
    state={'mode':'lexical','semantic_status':'unavailable'}
    if model is not None and passages and ranking != 'lexical':
        try:
            indices=_hybrid(vault,model,query,passages,indices if ranking=='hybrid' else [],limit)
            state={'mode':ranking,'semantic_status':'available','embedding_model':model.metadata}
        except (ModelUnavailable,ValueError) as error:
            state['semantic_reason']=str(error)
    matches=[]
    remaining=budget
    for idx in indices:
        if not remaining:
            break
        row=passages[idx]
        excerpt=row['text'][:remaining]
        matches.append({'heading':row['heading'],'text':excerpt,
                        'truncated':len(excerpt)<len(row['text']),'citation':row['citation']})
        remaining-=len(excerpt)
    return {'snapshot':pin['id'],'engine':engine,'matches':matches,**state,
            'coverage':'matched' if matches else 'missing'}


def attach_evidence(report, retrieval):
    report['knowledge']['vault_snapshot']=retrieval['snapshot']
    report['offline_evidence']={
        'coverage':retrieval['coverage'],'mode':retrieval['mode'],
        'semantic_status':retrieval['semantic_status'],
        'citations':[match['citation'] for match in retrieval['matches']],
    }
    return report
