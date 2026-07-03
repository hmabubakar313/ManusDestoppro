import json
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from enum import Enum

from core.ollama_client import OllamaClient

class ReflectionDecision(str, Enum):
    CONTINUE = "continue"
    REPLAN = "replan"
    RETRY_WITH_FIX = "retry_with_fix"
    CHANGE_STRATEGY = "change_strategy"
    STOP = "stop"

class StrategyAnalysis(BaseModel):
    root_cause: str = Field(description="The underlying reason why the step failed or was suboptimal.")
    improvement_suggestion: str = Field(description="Specific advice on how to improve the approach or code.")
    code_fix: Optional[str] = Field(description="If applicable, a corrected version of the Python code to retry.")
    is_partial_success: bool = Field(description="True if the step achieved some progress but not the full goal.")
    is_wrong_direction: bool = Field(description="True if the current approach is leading away from the goal.")

class ReflectionOutput(BaseModel):
    decision: ReflectionDecision = Field(description="The decision made after reflection: continue, replan, retry_with_fix, change_strategy, or stop.")
    feedback: str = Field(description="Constructive feedback or reason for the decision.")
    success: bool = Field(description="True if the previous step was successful, False otherwise.")
    strategy_analysis: Optional[StrategyAnalysis] = Field(description="Deep analysis of the execution strategy and potential improvements.")
    goal_completion_score: float = Field(description="Score (0.0 to 1.0) indicating how much of the overall goal is completed.")

class ReflectionSystem:
    """
    Deep Reflection Engine: Evaluates goal completion, detects partial success, 
    wrong directions, and wasted iterations.
    
    100% Local-First: Uses OllamaClient with Gemma3-4B for reflection.
    """
    def __init__(self, ollama_client: Optional[OllamaClient] = None):
        self.ollama_client = ollama_client or OllamaClient()
        # El modelo para el Critic/Reflection es gemma3:4b según el mapa de agentes
        self.model = "gemma3:4b"

    async def reflect(self, goal: str, previous_step_description: str, step_result: Dict[str, Any], task_history: str) -> ReflectionOutput:
        """
        Performs a deep reflection on the outcome of the previous step using local LLM.
        """
        print(f"ReflectionSystem: Performing deep strategy analysis with {self.model}...")
        
        step_summary = step_result.get("summary", "No summary provided.")
        execution_details = json.dumps(step_result.get("result", {}), indent=2)

        system_prompt = (
            "You are a Principal AI Reflection System. Your goal is to enable self-improvement in an autonomous agent.\n"
            "Analyze the previous step's execution. Evaluate GOAL COMPLETION, not just execution success.\n\n"
            "Decisions:\n"
            "- 'continue': Success! Proceed to the next step.\n"
            "- 'replan': The current plan is no longer valid; a new sequence of steps is needed.\n"
            "- 'retry_with_fix': The specific code or tool call failed, but can be fixed with a better implementation.\n"
            "- 'change_strategy': The current approach (e.g., using code) is not working; try a different strategy (e.g., using a tool).\n"
            "- 'stop': Goal achieved or task impossible.\n\n"
            "Detect:\n"
            "- Partial success: Some progress made, but not enough.\n"
            "- Wrong direction: The approach is fundamentally flawed for this task.\n"
            "- Wasted iterations: The agent is repeating similar actions without progress.\n\n"
            "IMPORTANT: You MUST respond with a valid JSON object matching the required schema."
        )
        
        user_prompt = (
            f"Overall Goal: {goal}\n"
            f"Step Description: {previous_step_description}\n"
            f"Step Summary: {step_summary}\n"
            f"Execution Details: {execution_details}\n"
            f"Task History: {task_history}\n\n"
            "Analyze the execution and provide the reflection output in JSON format."
        )
        
        try:
            # Usar el cliente de Ollama para obtener una respuesta estructurada
            response = self.ollama_client.generate(
                model=self.model,
                system_prompt=system_prompt,
                prompt=user_prompt,
                format="json"
            )
            
            # Parsear la respuesta JSON
            data = json.loads(response)
            reflection_output = ReflectionOutput(**data)
            
            print(f"ReflectionSystem: Decision - {reflection_output.decision.value} (Goal Score: {reflection_output.goal_completion_score})")
            
            if reflection_output.strategy_analysis:
                if reflection_output.strategy_analysis.is_wrong_direction:
                    print("ReflectionSystem: WARNING - Wrong direction detected.")
                if reflection_output.strategy_analysis.is_partial_success:
                    print("ReflectionSystem: Partial success detected.")
                    
            return reflection_output
            
        except Exception as e:
            print(f"ReflectionSystem: Error during reflection: {e}")
            # Fallback to a safe decision
            return ReflectionOutput(
                decision=ReflectionDecision.REPLAN,
                feedback=f"Reflection failed due to error: {e}",
                success=False,
                goal_completion_score=0.0
            )
