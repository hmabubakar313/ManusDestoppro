class CLI:
    def __init__(self):
        pass

    def display_message(self, message):
        print(f"[UI] {message}")

    def get_user_input(self, prompt):
        return input(f"[UI] {prompt}")

    def start(self):
        self.display_message("CLI started. Type 'help' for commands.")
        while True:
            command = self.get_user_input("> ").strip().lower()
            if command == 'exit':
                self.display_message("Exiting CLI.")
                break
            elif command == 'help':
                self.display_message("Available commands: help, exit")
            else:
                self.display_message(f"Unknown command: {command}")
