import asyncio
import traceback
import json
from typing import Any, Dict, Optional, List
from pydantic import BaseModel, Field
from executor.code_executor import CodeExecutor
from tools.registry import ToolRegistry
from memory.memory_layer import MemoryLayer
from tasks.task_state import TaskStep, StepStatus

class CodeAttempt(BaseModel):
    code: str = Field(description="The Python code executed.")
    stdout: str = Field(description="Standard output of the execution.")
    stderr: str = Field(description="Standard error of the execution.")
    success: bool = Field(description="True if the code executed without runtime errors.")
    score: float = Field(default=0.0, description="Score (0.0 to 1.0) based on correctness, completeness, and efficiency.")
    analysis: str = Field(default="", description="Analysis of the execution result.")

class CodeActExecutor:
    """
    Advanced CodeAct Engine: Executes dynamic Python code with scoring, 
    comparison between attempts, and iterative refinement.
    
    100% Local-First: Executes code exclusively within the selected local sandbox.
    """
    def __init__(self, executor: CodeExecutor, registry: ToolRegistry, memory: MemoryLayer):
        self.executor = executor
        self.registry = registry
        self.memory = memory
        self.attempts: List[CodeAttempt] = []

    async def execute_codeact(self, code: str, step: Optional[TaskStep] = None) -> Dict[str, Any]:
        """
        Executes the provided Python code and captures the outcome with scoring.
        """
        print(f"CodeActExecutor: Executing dynamic code block...")
        
        # Ensure we are connected to the sandbox
        if not self.executor.is_connected:
            await self.executor.connect()

        try:
            # Execute via the underlying Multi-Runtime Sandbox Engine
            task_desc = step.description if step else "Dynamic Python execution"
            result = await self.executor.execute_python(code, task_description=task_desc)
            
            # Create a new attempt record
            attempt = CodeAttempt(
                code=code,
                stdout=result.get("output", ""),
                stderr=result.get("error", "") if result.get("error") else "",
                success=result.get("success", False)
            )
            
            # Perform internal scoring and analysis
            attempt.score = self._score_attempt(attempt, step)
            attempt.analysis = self._analyze_attempt(attempt, step)
            
            # Store attempt in history
            self.attempts.append(attempt)
            
            # Select the best version of code if multiple attempts exist
            best_attempt = self._select_best_attempt()
            
            summary = f"Code executed. Score: {attempt.score:.2f}. {attempt.analysis}"
            if not attempt.success:
                summary = f"Code execution failed: {attempt.stderr[:100]}"

            # Store in memory
            self.memory.store_tool_usage(
                tool_name="codeact_engine", 
                tool_args={"code": code, "attempt_count": len(self.attempts)}, 
                result={
                    "result": result,
                    "score": attempt.score,
                    "analysis": attempt.analysis,
                    "success": attempt.success
                }
            )

            return {
                "status": StepStatus.COMPLETED if attempt.success and attempt.score > 0.7 else StepStatus.FAILED,
                "result": result,
                "summary": summary,
                "error": attempt.stderr if not attempt.success else None,
                "score": attempt.score,
                "best_code": best_attempt.code if best_attempt else code
            }

        except Exception as e:
            error_stack = traceback.format_exc()
            print(f"CodeActExecutor: Critical error: {e}")
            return {
                "status": StepStatus.FAILED,
                "error": str(e),
                "stack_trace": error_stack,
                "summary": f"Critical error in CodeAct Engine: {e}"
            }

    def _score_attempt(self, attempt: CodeAttempt, step: Optional[TaskStep]) -> float:
        """
        Scores the attempt based on correctness, completeness, and efficiency.
        """
        score = 0.0
        if attempt.success:
            score += 0.4  # Correctness (no runtime error)
            
            # Completeness: Check if output contains expected results
            if step and step.expected_result:
                expected = step.expected_result.lower()
                actual = (attempt.stdout + attempt.analysis).lower()
                
                # More robust check for expected result presence
                if expected in actual:
                    score += 0.4
                elif any(word in actual for word in expected.split() if len(word) > 3):
                    score += 0.2
                else:
                    # If expected result is not clearly present, penalize completeness
                    score -= 0.1
            else:
                # If no expected result, assume partial completeness if there's any output
                if attempt.stdout:
                    score += 0.2
            
            # Efficiency: Simple heuristic based on code length and output
            if len(attempt.code) < 1000 and len(attempt.stdout) > 0:
                score += 0.2
        else:
            # Penalize for errors, but give some credit if stderr suggests a clear path to fix
            if "error" in attempt.stderr.lower() and "syntax" not in attempt.stderr.lower():
                score -= 0.2 # Minor penalty for runtime errors that are not syntax
            else:
                score -= 0.4 # Larger penalty for syntax errors or unclear errors

        return max(0.0, min(score, 1.0))

    def _analyze_attempt(self, attempt: CodeAttempt, step: Optional[TaskStep]) -> str:
        """
        Provides a brief analysis of the execution result.
        """
        if not attempt.success:
            if "syntax error" in attempt.stderr.lower():
                return f"Failed due to syntax error: {attempt.stderr}"
            return f"Failed due to runtime error: {attempt.stderr}"
        
        if step and step.expected_result:
            expected = step.expected_result.lower()
            actual = (attempt.stdout + attempt.analysis).lower()
            if expected in actual:
                return "Excellent execution, goal achieved and expected result found."
            elif any(word in actual for word in expected.split() if len(word) > 3):
                return "Partial success, some progress made towards expected result."
            else:
                return "Execution completed, but expected result was not clearly found in output."
        
        if attempt.score > 0.8:
            return "Excellent execution, goal achieved."
        elif attempt.score > 0.5:
            return "Partial success, some progress made."
        else:
            return "Execution completed but results are unclear or incomplete."

    def _select_best_attempt(self) -> Optional[CodeAttempt]:
        """
        Selects the attempt with the highest score.
        """
        if not self.attempts:
            return None
        return max(self.attempts, key=lambda x: x.score)

    async def execute_step(self, step: TaskStep) -> Dict[str, Any]:
        """
        Adapter to fulfill the ActionEngine interface but using CodeAct logic.
        """
        if step.tool in ["code_executor_tool", "codeact", "python"]:
            code = step.tool_args.get("code", "")
            return await self.execute_codeact(code, step)
        
        # Fallback to standard tool execution
        tool = self.registry.get_tool(step.tool)
        if not tool:
            return {
                "status": StepStatus.FAILED, 
                "error": f"Tool {step.tool} not found", 
                "summary": "Execution failed: Tool not found."
            }
            
        try:
            result = await tool.execute(**step.tool_args)
            # Store tool usage in memory for non-codeact tools as well
            self.memory.store_tool_usage(step.tool, step.tool_args, result)
            return {
                "status": StepStatus.COMPLETED,
                "result": result,
                "summary": f"Tool {step.tool} executed successfully."
            }
        except Exception as e:
            # Store tool usage in memory even if it fails
            self.memory.store_tool_usage(step.tool, step.tool_args, {"status": StepStatus.FAILED, "error": str(e)})
            return {
                "status": StepStatus.FAILED,
                "error": str(e),
                "summary": f"Tool {step.tool} failed: {e}"
            }
