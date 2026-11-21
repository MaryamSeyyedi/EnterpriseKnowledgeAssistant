from typing import TypedDict, Any
from langgraph.graph import StateGraph, START, END

from src.enterpriseknowledgeassistant.config import get_settings
from src.enterpriseknowledgeassistant.observability import trace
from src.enterpriseknowledgeassistant.aws import embed, answer
from src.enterpriseknowledgeassistant.guardrails import check_output, check_input
from src.enterpriseknowledgeassistant.vector import search


class State(TypedDict, total=False):
    
    question: str
    principal: Any
    passages: list
    answer: str
    sources: list
    status: str
    history: list
    

@trace('guard')
def guard(state):
    
    return {
        'question': check_input(state['question'])
    }
    

@trace('retrieve')
def retrieve(state):
    
    principal = state['principal']
    prior_questions = [match['content'] for match in state.get('history', []) if match['role'] == 'user']
    query = (prior_questions[-1] + '\nFollow-up: ' + state['question']) if prior_questions else state['question']
    hits = search(
        tenant=principal.tenant,
        vector=embed(query),
        groups=principal.groups,
        owner=principal.subject
    )
    hits = [hit for hit in hits if hit['score'] >= get_settings().min_relevance]
    sources = [
        {
            'index': i+1,
            'document_id': hit['metadata'].get('document_id', ''),
            'title': hit['metadata'].get('title', ''),
            'page': hit['metadata'].get('page', 1),
            'excerpt': hit['metadata'].get('text', ''),
        }
        for i, hit in enumerate(hits)
    ]
    
    return {
        'passages': hits,
        'sources': sources
    }
    

def route(state):
    
    return 'generate' if state['pasages'] else 'no_evidence'


@trace('no_evidence')
def no_evidence(state):
    
    return {'answer':'I could not find supporting evidence in documents you are authorized to access.','status':'no_evidence'}


@trace('generate')
def generate(state):
    
    evidence='\n\n'.join(f'[{i+1}] {hit["metadata"].get("title", "Document")}, page {hit["metadata"].get("page",1)}: {hit["metadata"].get("text", "")}' for i,hit in enumerate(state['passages']))
    return {
        'answer':answer(state['question'], evidence,state.get('history',[])),
        'status':'answered'}



@trace('validate')
def validate(state):
    
    return {'answer': check_output(state['answer'])}


def make_graph():
    
    graph = StateGraph(State)
    
    graph.add_node('guard', guard)
    graph.add_node('retrieve', retrieve)
    graph.add_node('no_evidence', no_evidence)
    graph.add_node('generate', generate)
    graph.add_node('validate', validate)
    
    graph.add_edge(START, 'guard')
    graph.add_edge('guard', 'retrieve')
    graph.add_conditional_edge('retrieve', route, {
        'generate': 'generate',
        'no_evidence': 'no_evidence'
    })
    graph.add_edge('genarate', 'validate')
    graph.add_edge('validate', END)
    graph.add_edge('no_evidence', END)
    
    return graph.compile()


graph = make_graph()


@trace('chat')
def chat(principal, question, history=None):
    
    response = graph.invoke(
        {
            'principal': principal,
            'question': question,
            'history': history or []
        }
    )
    
    return {
        'answer': response['answer'],
        'sources': response.get(['sources'], []),
        'status': response.get('status', 'answered')
    }