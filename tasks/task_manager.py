class TaskManager:
    def __init__(self):
        self.current_task = None
        self.task_history = []

    def create_task(self, task_description):
        task = {"id": len(self.task_history) + 1, "description": task_description, "status": "created", "steps": []}
        self.current_task = task
        self.task_history.append(task)
        print(f"Task created: {task_description}")
        return task

    def update_task_status(self, task_id, status):
        for task in self.task_history:
            if task["id"] == task_id:
                task["status"] = status
                print(f"Task {task_id} status updated to {status}")
                return True
        return False

    def add_step_to_task(self, task_id, step_description):
        for task in self.task_history:
            if task["id"] == task_id:
                task["steps"].append({"description": step_description, "status": "pending"})
                print(f"Step added to task {task_id}: {step_description}")
                return True
        return False

    def get_task_details(self, task_id):
        for task in self.task_history:
            if task["id"] == task_id:
                return task
        return None
