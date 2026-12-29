from collections.abc import Callable

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.llm.base import LLM
from app.agent.nodes import AgentNodes, AgentState


def build_graph(llm: LLM, checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    nodes = AgentNodes(llm)
    graph = StateGraph(AgentState)
    for node in (
        nodes.extract,
        nodes.ask_question,
        nodes.wait_for_answer,
        nodes.analyse,
        nodes.explain,
        nodes.save_recommendation,
        nodes.wait_for_manager,
        nodes.finish,
        nodes.fail,
    ):
        graph.add_node(node.__name__, node)

    graph.add_edge(START, "extract")
    graph.add_conditional_edges("extract", _after_extract, ["fail", "ask_question", "analyse"])
    graph.add_edge("ask_question", "wait_for_answer")
    graph.add_edge("wait_for_answer", "extract")
    graph.add_conditional_edges("analyse", _fail_or("explain"), ["fail", "explain"])
    graph.add_conditional_edges(
        "explain", _fail_or("save_recommendation"), ["fail", "save_recommendation"]
    )
    graph.add_edge("save_recommendation", "wait_for_manager")
    graph.add_edge("wait_for_manager", "finish")
    graph.add_edge("finish", END)
    graph.add_edge("fail", END)
    return graph.compile(checkpointer=checkpointer)


def _after_extract(state: AgentState) -> str:
    if state.get("error"):
        return "fail"
    return "ask_question" if state["missing"] else "analyse"


def _fail_or(next_node: str) -> Callable[[AgentState], str]:
    def route(state: AgentState) -> str:
        return "fail" if state.get("error") else next_node

    return route
