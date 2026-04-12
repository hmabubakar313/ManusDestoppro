"""
ModelRouter — Dynamic Model Selector
====================================
Selects the best Ollama model based on task type and complexity.
"""

from typing import Dict, Any

class ModelRouter:
    """
    Intelligent routing for model selection to balance performance and efficiency.
    """

    def __init__(self):
        # Configuration for model mapping
        self.model_map = {
            "simple":   "smollm3:3b",
            "moderate": "qwen3:4b",
            "complex":  "qwen2.5:14b"
        }

        # Stage specific model assignments (for orchestration stages)
        self.stage_models = {
            "intent_parser": "qwen2.5:14b", # Intent requires high precision
            "clarifier":     "qwen2.5:14b", # Questions require high intelligence
            "refiner":       "qwen2.5:14b", # Polishing requires good tone/nuance
            "planner":       "moderate",    # Dynamic selection based on task complexity
            "executor":      "moderate"     # Dynamic selection based on task complexity
        }

        # Override for specific task types if needed
        self.task_overrides = {
            "coding": {
                "moderate": "qwen3:4b",
                "complex":  "qwen2.5:14b"
            },
            "research": {
                "moderate": "qwen3:4b",
                "complex":  "qwen2.5:14b"
            }
        }

    def select_model(self, task_type: str, complexity: str, stage: str = "executor") -> str:
        """
        Dynamically selects the best model for the given task metadata or orchestration stage.
        """
        # If it's a critical orchestration stage, use its assigned model
        if stage in ["intent_parser", "clarifier", "refiner"]:
            return self.stage_models[stage]

        complexity = complexity.lower().strip()
        task_type = task_type.lower().strip()

        # Check for task-specific overrides
        if task_type in self.task_overrides:
            if complexity in self.task_overrides[task_type]:
                return self.task_overrides[task_type][complexity]

        # Default to complexity-based mapping
        return self.model_map.get(complexity, self.model_map["moderate"])

    def get_routing_info(self, task_type: str, complexity: str) -> Dict[str, str]:
        """
        Returns a dictionary with routing metadata for UI display.
        """
        model = self.select_model(task_type, complexity)
        return {
            "model_name": model,
            "task_type": task_type,
            "complexity": complexity
        }
