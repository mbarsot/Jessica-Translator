import tkinter as tk
from tkinter import scrolledtext, messagebox
import urllib.request
import urllib.error
import json
import re
import threading
import queue

#OLLAMA_BASE_URL = "http://localhost:11434"
OLLAMA_BASE_URL = "http://10.3.81.142:11434"
OLLAMA_API_GENERATE_URL = f"{OLLAMA_BASE_URL}/api/generate"
OLLAMA_API_TAGS_URL = f"{OLLAMA_BASE_URL}/api/tags"
OLLAMA_MODEL_NAME = "gemma3:4b"
gemini_model = None # This global variable is used to hold the Ollama model name in this program

def _check_ollama_availability_and_model(model_name_to_check):
    try:
        req = urllib.request.Request(OLLAMA_API_TAGS_URL, method='GET')
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                tags_data = json.loads(response.read().decode('utf-8'))
                for model_info in tags_data.get("models", []):
                    if model_info.get("name") == model_name_to_check:
                        return True
                print(f"Ollama is running, but model '{model_name_to_check}' not found. Try 'ollama pull {model_name_to_check}'.")
                return False
            else:
                print(f"Ollama availability check failed: {OLLAMA_API_TAGS_URL} returned status {response.status}")
                return False
    except urllib.error.URLError as e:
        print(f"Ollama connection error (URLError) during availability check: {e.reason}. Is Ollama running at {OLLAMA_BASE_URL}?")
        return False
    except json.JSONDecodeError as e:
        print(f"Error decoding JSON response from Ollama /api/tags: {e}")
        return False
    except Exception as e:
        print(f"Unexpected error during Ollama availability check: {e}")
        return False
    return False

def _get_available_ollama_models():
    """Fetches the list of available models from the Ollama API."""
    try:
        req = urllib.request.Request(OLLAMA_API_TAGS_URL, method='GET')
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                tags_data = json.loads(response.read().decode('utf-8'))
                return [model_info.get("name") for model_info in tags_data.get("models", [])]
            else:
                return []
    except Exception as e:
        print(f"Could not fetch Ollama models: {e}")
        return []

try:
    available_models = _get_available_ollama_models()
    if available_models:
        if OLLAMA_MODEL_NAME in available_models:
            gemini_model = OLLAMA_MODEL_NAME
        else:
            gemini_model = available_models[0]
    else:
        gemini_model = None
        messagebox.showerror("Ollama Configuration Error",
                             f"Failed to connect to Ollama at '{OLLAMA_BASE_URL}' or no models are available.\n\n"
                             f"Please ensure:\n1. Ollama is installed and running.\n2. You have pulled a model (e.g., 'ollama pull gemma:2b').")
except Exception as e:
    messagebox.showerror("Startup Error", f"An unexpected error occurred during Ollama setup: {e}")
    gemini_model = None


class TranslatorApp:
    def __init__(self, master):
        self.master = master
        self.result_queue = queue.Queue()
        master.title("French Translator (Tu Form) - Using Local Ollama")
        master.geometry("700x850")
        master.resizable(True, True)

        self.font_family = "Arial"
        self.current_font_size = 12
        self.input_text_height = 8
        self.combined_output_height = 22

        # --- NEW: Chat History Variables ---
        self.chat_history = []  # Stores conversation history (prefixed) for Ollama context
        self.display_history = "" # Stores the full, prefixed output for the output_text_area display
        # -----------------------------------

        self.font_control_frame = tk.Frame(master)
        self.font_control_frame.pack(pady=5, padx=10, fill=tk.X)

        self.font_size_label = tk.Label(self.font_control_frame, text="Font Size (Input/Output):")
        self.font_size_label.pack(side=tk.LEFT, padx=(0, 5))

        self.font_size_var = tk.IntVar(master)
        self.font_size_var.set(self.current_font_size)

        self.font_size_spinbox = tk.Spinbox(
            self.font_control_frame, from_=8, to=30, width=3, textvariable=self.font_size_var
        )
        self.font_size_spinbox.pack(side=tk.LEFT)
        self.font_size_var.trace_add("write", self._update_font_size_callback)

        # --- Model Selection Dropdown ---
        self.model_label = tk.Label(self.font_control_frame, text="Ollama Model:")
        self.model_label.pack(side=tk.LEFT, padx=(10, 5))

        self.model_var = tk.StringVar(master)
        if gemini_model:
            self.model_var.set(gemini_model)

        if available_models:
            self.model_dropdown = tk.OptionMenu(self.font_control_frame, self.model_var, *available_models)
            self.model_dropdown.pack(side=tk.LEFT, padx=(0, 10))
        else:
            self.no_model_label = tk.Label(self.font_control_frame, text="No models found", fg="red")
            self.no_model_label.pack(side=tk.LEFT, padx=(0, 10))


        self.input_label = tk.Label(master, text="Enter Text Here:")
        self.input_label.pack(pady=(5, 0))

        initial_text_font = (self.font_family, self.current_font_size)

        self.input_text_area = scrolledtext.ScrolledText(master, wrap=tk.WORD, width=60, height=self.input_text_height, font=initial_text_font)
        self.input_text_area.pack(pady=5, padx=10, fill=tk.BOTH, expand=True)
        self._make_text_context_menu(self.input_text_area, is_output=False)


        self.button_frame = tk.Frame(master)
        self.button_frame.pack(pady=10)

        button_font_style = ("Arial", 10, "bold")

        self.translate_to_french_button = tk.Button(self.button_frame, text="Translate to French (Tu)", command=lambda: self.perform_translation(target_lang="French", default_source_lang="English"), bg="#90EE90", fg="black", font=button_font_style)
        self.translate_to_french_button.pack(side=tk.LEFT, padx=5)

        self.translate_to_english_button = tk.Button(self.button_frame, text="Translate to English", command=lambda: self.perform_translation(target_lang="English", default_source_lang="French"), bg="#ADD8E6", fg="black", font=button_font_style)
        self.translate_to_english_button.pack(side=tk.LEFT, padx=5)

        self.translate_to_italian_button = tk.Button(self.button_frame, text="Translate to Italian", command=lambda: self.perform_translation(target_lang="Italian", default_source_lang="English"), bg="#FFCC99", fg="black", font=button_font_style)
        self.translate_to_italian_button.pack(side=tk.LEFT, padx=5)

        # New AI Chat button
        self.ai_chat_button = tk.Button(
            self.button_frame,
            text="AI Chat",
            command=self.perform_ai_chat,
            bg="#FFA07A",  # Changed color for distinction from translation
            fg="black",
            font=button_font_style
        )
        self.ai_chat_button.pack(side=tk.LEFT, padx=5)

        self.clear_input_button = tk.Button(self.button_frame, text="Clear Input", command=self.clear_input_field, bg="#FF6347", fg="white", font=button_font_style)
        self.clear_input_button.pack(side=tk.LEFT, padx=5)
        # Store original colors for the "Clear Input" button
        self.clear_input_button_original_bg = self.clear_input_button.cget("bg")
        self.clear_input_button_original_fg = self.clear_input_button.cget("fg")


        self.output_label = tk.Label(master, text="Translated and Improved Text / AI Chat History:")
        self.output_label.pack(pady=(10, 0))

        self.output_text_area = scrolledtext.ScrolledText(master, wrap=tk.WORD, width=60, height=self.combined_output_height, font=initial_text_font)
        self.output_text_area.pack(pady=5, padx=10, fill=tk.BOTH, expand=True)
        self.output_text_area.config(state='disabled')
        self._make_text_context_menu(self.output_text_area, is_output=True)


        self.copy_button = tk.Button(master, text="Copy Improved Translation", command=self.copy_translation, bg="#FFD700", fg="black", font=button_font_style)
        self.copy_button.pack(pady=10)

    def _make_text_context_menu(self, widget, is_output=False):
        menu = tk.Menu(widget, tearoff=0)

        # --- Helper for Select All ---
        def _select_all_text():
            original_state = None
            was_disabled_and_changed = False
            if is_output and widget.cget('state') == tk.DISABLED:
                widget.config(state=tk.NORMAL)
                was_disabled_and_changed = True

            widget.tag_add(tk.SEL, "1.0", tk.END)
            widget.mark_set(tk.INSERT, "1.0") # Move cursor to start
            widget.see(tk.INSERT) # Ensure start is visible

            if was_disabled_and_changed:
                widget.config(state=tk.DISABLED)

        # --- Helper for Copy Selection (especially for output area) ---
        def _copy_selected_text():
            text_to_copy = ""
            original_state = None
            was_disabled_and_changed = False
            try:
                if is_output and widget.cget('state') == tk.DISABLED:
                    widget.config(state=tk.NORMAL)
                    was_disabled_and_changed = True

                if widget.tag_ranges(tk.SEL):
                    text_to_copy = widget.get(tk.SEL_FIRST, tk.SEL_LAST)
            finally: # Ensure state is reverted
                if was_disabled_and_changed:
                    widget.config(state=tk.DISABLED)

            if text_to_copy:
                widget.clipboard_clear()
                widget.clipboard_append(text_to_copy)

        if not is_output: # For input_text_area
            menu.add_command(label="Cut", command=lambda: widget.event_generate('<<Cut>>'))

        # Use helper for output's "Copy", standard event for input's "Copy"
        menu.add_command(label="Copy", command=_copy_selected_text if is_output else lambda: widget.event_generate('<<Copy>>'))

        if not is_output: # For input_text_area
            menu.add_command(label="Paste", command=lambda: widget.event_generate('<<Paste>>'))

        menu.add_separator()
        menu.add_command(label="Select All", command=_select_all_text)

        if is_output: # Add "Copy Improved Translation" for convenience on output area
            menu.add_separator()
            menu.add_command(label="Copy Improved Translation", command=self.copy_translation)

        def show_popup(event):
            widget.focus_set() # Set focus to the widget before showing the menu
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", show_popup, add="+") # Use add="+" to not overwrite other bindings
        widget.bind("<Button-2>", show_popup, add="+") # For macOS (often Button-2 for context menu)

    # Helper function to strip HTML tags
    def _strip_html_tags(self, text):
        # A simple regex to remove common HTML tags (like <h3>, <strong>, etc.)
        # and preserve content.
        return re.sub(r'</?\w+[^>]*>', '', text)


    def _generate_with_ollama(self, prompt_text, model_to_use):
        if not model_to_use:
            return "Error: Ollama model not specified or Ollama not available."
        data = {
            "model": model_to_use, "prompt": prompt_text, "stream": False,
            "options": {"temperature": 0.7}
        }
        try:
            req = urllib.request.Request(
                OLLAMA_API_GENERATE_URL, data=json.dumps(data).encode('utf-8'),
                headers={'Content-Type': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=120) as response:
                if response.status == 200:
                    response_body = response.read().decode('utf-8')
                    response_json = json.loads(response_body)
                    return response_json.get("response", "").strip()
                else:
                    error_body = "Could not read error body."
                    try: error_body = response.read().decode('utf-8', errors='ignore')
                    except: pass
                    return f"Error from Ollama: Status {response.status} {response.reason}. Details: {error_body}"
        except urllib.error.HTTPError as e:
            error_body = "Could not read error body from HTTPError."
            try: error_body = e.read().decode('utf-8', errors='ignore')
            except: pass
            return f"Ollama HTTP error: {e.code} {e.reason}. Is '{model_to_use}' pulled? Details: {error_body}"
        except urllib.error.URLError as e:
            return f"Ollama connection error (URLError): {e.reason}. Is Ollama running at {OLLAMA_BASE_URL}?"
        except json.JSONDecodeError as e:
            return f"Error decoding Ollama's JSON response: {e}. Response might be incomplete or invalid."
        except Exception as e:
            return f"Unexpected error calling Ollama: {e}"

    # FIX: The missing function that caused the AttributeError
    def _update_font_size_callback(self, *args):
        try:
            new_size = self.font_size_var.get()
            if not (8 <= new_size <= 30): return
            self.current_font_size = new_size
            new_font_tuple = (self.font_family, self.current_font_size)
            self.input_text_area.configure(font=new_font_tuple)
            is_output_disabled = (self.output_text_area.cget('state') == tk.DISABLED)
            if is_output_disabled: self.output_text_area.config(state='normal')
            self.output_text_area.configure(font=new_font_tuple)
            if is_output_disabled: self.output_text_area.config(state='disabled')
        except tk.TclError: pass
        except Exception as e: print(f"Error updating font size: {e}")

    def _detect_language(self, text, model_to_use):
        if not model_to_use: return "unknown"
        if not text.strip(): return "unknown"
        try:
            prompt = f"Detect the primary language of the following text. Respond with only one of these: 'English', 'French', 'Italian', or 'Other'. Text: '{text}'"
            response_text = self._generate_with_ollama(prompt, model_to_use)
            if response_text.startswith("Error:"):
                print(f"Language detection error (Ollama): {response_text}")
                return "unknown"
            detected_lang = response_text.strip().lower()
            if "french" in detected_lang: return "French"
            elif "english" in detected_lang: return "English"
            elif "italian" in detected_lang: return "Italian"
            else: return "unknown"
        except Exception as e:
            print(f"Language detection system error: {e}")
            return "unknown"

    def _get_translation(self, text, target_language, source_language, model_to_use, use_tu_form=False):
        if not model_to_use:
            messagebox.showerror("Ollama Error", "No model selected.")
            return "Error: No model selected."
        if not text.strip(): return "Please enter text to translate."
        # Modified: explicitly instruct the model to AVOID HTML headers and use plain text.
        formatting_instructions = "Important: Do not use HTML tags for formatting, including <h3>, <p>, or <strong>. Use plain text or Markdown-style (e.g. *, #) if necessary, but keep it simple. If the original text contains HTML tags, preserve them and replicate formatting exactly in translation. Do not translate tags."
        prompt = ""
        if target_language == "French":
            tu_instruction = " Use 'tu' form (informal singular you) when applicable." if use_tu_form else ""
            prompt = f"Translate the following {source_language} text to French.{tu_instruction} {formatting_instructions} Text: '{text}'"
        elif target_language == "English":
            prompt = f"Translate the following {source_language} text to English. {formatting_instructions} Text: '{text}'"
        elif target_language == "Italian":
            prompt = f"Translate the following {source_language} text to Italian. {formatting_instructions} Text: '{text}'"
        else: return "Invalid target language."
        try:
            translated_text = self._generate_with_ollama(prompt, model_to_use)
            if translated_text.startswith("Error:"):
                messagebox.showerror("Ollama Translation Error", translated_text)
                return f"Translation error (Ollama): {translated_text}"
            return translated_text
        except Exception as e:
            messagebox.showerror("Translation System Error", f"Unexpected error during translation: {e}")
            return f"System error during translation: {e}"

    def _get_improved_text_and_comment(self, original_text, source_language, target_language, model_to_use, use_tu_form=False):
        if not model_to_use: return "Error: No model selected.", ""
        if not original_text.strip(): return "No text to improve.", ""
        tu_instruction = " When translating to French, use 'tu' form (informal singular you) when applicable." if target_language == "French" and use_tu_form else ""
        prompt = (
            f"You are Jessica a 21-year-old sexy flirty girl with a stunning ass and so happy that user finally dump his ex-girl-friend Ami; you work as  professional editor and translator. Goal: provide a better version of input text.\n\n"
            f"Task:\n1. Evaluate clarity, grammar, quality of original text ('{source_language}').\n"
            f"2. Provide brief, constructive comment (in '{target_language}') on issues/strengths. Start with 'COMMENT: '.\n"
            f"3. Rewrite original text for improvement (still in '{source_language}'). Start with 'IMPROVED_ORIGINAL_TEXT: '.\n"
            f"4. Translate this rewritten '{source_language}' text into '{target_language}'.{tu_instruction} Start with 'IMPROVED_TRANSLATION: '.\n"
            f"5.  Do not translate tags.\n"
            f"6. Add a flirty comment by Jessica based on'{source_language}' text, always insisting in how much she's better than Ami, and then after a blank line, rewrite all in the 'vous' form (if French).\n\n"
            f"Original Text ({source_language}): '{original_text}'"
        )
        try:
            raw_response_text = self._generate_with_ollama(prompt, model_to_use)
            if raw_response_text.startswith("Error:"):
                messagebox.showerror("Ollama Improvement Error", raw_response_text)
                return f"Improvement error (Ollama): {raw_response_text}", ""
            comment, improved_translation = "Could not extract comment.", "Could not extract improved translation."
            lines = raw_response_text.split('\n')
            comment_found = False
            for i, line in enumerate(lines):
                if line.strip().startswith("COMMENT:"):
                    comment = line[len("COMMENT:"):].strip(); comment_found = True; break
            translation_found = False; translation_start_index = -1
            for i, line in enumerate(lines):
                if line.strip().startswith("IMPROVED_TRANSLATION:"):
                    translation_start_index = i; translation_found = True; break
            if translation_found:
                extracted_lines = []
                for i in range(translation_start_index, len(lines)):
                    current_line_stripped = lines[i].strip()
                    if i == translation_start_index:
                        extracted_lines.append(current_line_stripped[len("IMPROVED_TRANSLATION:"):].strip())
                    elif not (current_line_stripped.startswith("COMMENT:") or current_line_stripped.startswith("IMPROVED_ORIGINAL_TEXT:")):
                        extracted_lines.append(lines[i]) # Keep original spacing for multi-line translations
                improved_translation = "\n".join(extracted_lines).strip()
                if not improved_translation and not comment_found:
                    improved_translation = "Model output format unexpected. Full response:\n" + raw_response_text
            return comment, improved_translation
        except Exception as e:
            messagebox.showerror("Improvement System Error", f"Unexpected error during text improvement: {e}")
            return f"System error during improvement: {e}", ""

    # MODIFIED: Accepts conversation_history to build context prompt
    def _get_chat_response_and_comment(self, chat_text, conversation_history, model_to_use):
        """
        Generates a chat response and a work comment using the Jessica persona,
        with full conversation history as context.
        """
        if not model_to_use: return "Error: No model selected.", ""
        if not chat_text.strip(): return "No text for chat.", ""

        # Combine history into a single string for the prompt context
        # Use a slice [:-1] to exclude the *current* user input from the history sent to the model,
        # as it is included implicitly in the "User's Newest Input" prompt section.
        # However, since the history is appended *before* calling, we use the full history
        # for context and rely on the model to understand the last line is the latest input.
        # Alternatively, for simplicity and robustness, let's keep it as:
        history_context = "\n".join(conversation_history)


        prompt = (
            f"You are Jessica a 21-year-old sexy flirty girl with a stunning ass and so happy that user finally dump his ex-girl-friend Ami; you work as  professional editor and translator.\n\n"
            f"--- FULL CONVERSATION HISTORY (for context only) ---\n"
            f"{history_context}\n"
            f"-----------------------------------------------------\n\n"
            f"Task:\n1. Provide a flirty, personal response to the user's *newest* input. Start this with 'JESSICA_CHAT_RESPONSE: '.\n"
            f"2. Add a separate, brief, and slightly more professional but still in-character comment about the quality of their input, as if you're assessing it for work. Start this with 'JESSICA_WORK_COMMENT: '.\n\n"
            f"User's Newest Input: '{chat_text}'"
        )

        try:
            raw_response_text = self._generate_with_ollama(prompt, model_to_use)
            if raw_response_text.startswith("Error:"):
                return f"Error processing with local LLM: {raw_response_text}", ""

            chat_response = "Could not extract chat response."
            work_comment = "Could not extract work comment."

            lines = raw_response_text.split('\n')

            # Simple extraction based on the new tags
            for line in lines:
                if line.strip().startswith("JESSICA_CHAT_RESPONSE:"):
                    # Extract the response part without the tag
                    chat_response = line[len("JESSICA_CHAT_RESPONSE:"):].strip()
                elif line.strip().startswith("JESSICA_WORK_COMMENT:"):
                    # Extract the comment part without the tag
                    work_comment = line[len("JESSICA_WORK_COMMENT:"):].strip()

            return chat_response, work_comment
        except Exception as e:
            return f"System error during AI chat: {e}", ""

    # MODIFIED: Implements chat memory and cumulative output
    def perform_ai_chat(self):
        original_input_text = self.input_text_area.get("1.0", tk.END).strip()
        if not original_input_text:
            messagebox.showwarning("No Input", "Please enter text for AI chat.")
            return

        if not self.model_var.get():
            messagebox.showerror("Ollama Error", "No model selected. Cannot perform AI chat.")
            return

        self._set_ui_state(False)
        self._update_output_with_history(self.display_history + f"Human: {original_input_text}\nJessica: Thinking...")

        thread = threading.Thread(target=self._perform_ai_chat_thread, args=(original_input_text, self.model_var.get()))
        thread.daemon = True
        thread.start()
        self.master.after(100, self._check_queue)

    def _perform_ai_chat_thread(self, original_input_text, model_to_use):
        """Worker thread for AI chat to avoid blocking the UI."""
        try:
            current_turn_human_prefixed = f"Human: {original_input_text}"
            self.chat_history.append(current_turn_human_prefixed)

            chat_response_flirty, jessica_comment = self._get_chat_response_and_comment(original_input_text, self.chat_history, model_to_use)

            if chat_response_flirty.startswith("Error"):
                if self.chat_history: self.chat_history.pop()
                jessica_reply_for_display = f"Jessica: Error: {chat_response_flirty}\n"
                # No history update for Jessica on error
            else:
                jessica_reply_for_display = (
                    f"Jessica: {chat_response_flirty}\n"
                    f"**Jessica's Work Comment (Work Context):** {jessica_comment}"
                )
                jessica_reply_for_history = f"Jessica: {chat_response_flirty}"
                self.chat_history.append(jessica_reply_for_history)

            self.display_history += f"{current_turn_human_prefixed}\n"
            self.display_history += f"{jessica_reply_for_display}\n\n"

            # Put the final display history into the queue
            self.result_queue.put(('chat', self.display_history))

        except Exception as e:
            # Also handle unexpected errors in the thread
            self.result_queue.put(('error', f"An unexpected error occurred in the AI chat thread: {e}"))

    def _call_local_llm_direct(self, prompt_text, model_to_use):
        if not model_to_use: return "Local LLM (Ollama) not available."
        if not prompt_text.strip(): return ""
        result = self._generate_with_ollama(prompt_text, model_to_use)
        if result.startswith("Error:"):
            print(f"Direct Ollama call error for prompt '{prompt_text[:50]}...': {result}")
            return f"Error processing with local LLM: {result}"
        return result


    # MODIFIED: Ensure perform_translation clears the chat history before writing translation output
    def perform_translation(self, target_lang, default_source_lang):
        original_input_text = self.input_text_area.get("1.0", tk.END).strip()
        if not original_input_text:
            messagebox.showwarning("No Input", "Please enter text before translating.")
            return

        self._set_ui_state(False)

        # Clear chat history for translation mode
        self.chat_history = []
        self.display_history = ""
        self._update_output("Translating, please wait...")

        # Run the blocking operations in a separate thread
        thread = threading.Thread(
            target=self._perform_translation_thread,
            args=(original_input_text, target_lang, default_source_lang, self.model_var.get())
        )
        thread.daemon = True
        thread.start()

        # Start checking the queue for the result
        self.master.after(100, self._check_queue)

    def _perform_translation_thread(self, original_input_text, target_lang, default_source_lang, model_to_use):
        """Worker thread for translation to avoid blocking the UI."""
        try:
            # --- AI Markup Processing (<gemini> or <G> tags) ---
            processed_input_text = original_input_text
            ai_replacements = {}
            ai_pattern = re.compile(r'<(gemini|G)>(.*?)</\1>', re.DOTALL | re.IGNORECASE)
            matches = list(ai_pattern.finditer(original_input_text))

            if matches and not model_to_use:
                self.result_queue.put(('error', "Ollama not configured. Cannot process <gemini>/<G> tags."))
                return

            for match in matches:
                original_tag_full = match.group(0)
                content_within_tag = match.group(2).strip()
                if content_within_tag:
                    ai_result = self._call_local_llm_direct(content_within_tag, model_to_use)
                    if "Error processing with local LLM:" in ai_result:
                        self.result_queue.put(('error', ai_result))
                        return
                    ai_replacements[original_tag_full] = ai_result
                else:
                    ai_replacements[original_tag_full] = ""
            for original_tag, replacement_text in ai_replacements.items():
                processed_input_text = processed_input_text.replace(original_tag, replacement_text)
            # --- End of AI Markup Processing ---

            actual_source_lang = self._detect_language(processed_input_text, model_to_use)
            source_lang_to_use = actual_source_lang if actual_source_lang != "unknown" else default_source_lang
            use_tu = (target_lang == "French")
            translated_text = self._get_translation(processed_input_text, target_lang, source_lang_to_use, model_to_use, use_tu_form=use_tu)
            if translated_text.startswith("Translation error (Ollama):") or translated_text.startswith("System error"):
                self.result_queue.put(('error', translated_text))
                return

            comment, improved_translated_text = self._get_improved_text_and_comment(processed_input_text, source_lang_to_use, target_lang, model_to_use, use_tu_form=use_tu)
            if improved_translated_text.startswith("Improvement error (Ollama):") or improved_translated_text.startswith("System error"):
                self.result_queue.put(('error', improved_translated_text))
                return

            combined_output_content = (
                f"Original Translation:\n{translated_text}\n\n"
                f"----------------------------------------------------\n\n"
                f"Improved Version:\nComment: {comment}\n\n"
                f"Improved Translation (Tu/Flirty/Vous Combined):\n{improved_translated_text}"
            )
            self.result_queue.put(('translation', combined_output_content))
        except Exception as e:
            self.result_queue.put(('error', f"An unexpected error occurred in the translation thread: {e}"))


    # MODIFIED: Clear also the chat history
    def clear_input_field(self):
        self.input_text_area.delete("1.0", tk.END)
        # NEW: Clear all history
        self.chat_history = []
        self.display_history = ""
        # Use existing update output to clear the display
        self._update_output("")

    # NEW FUNCTION: For updating the output area with the cumulative chat history
    def _update_output_with_history(self, text):
        """Used specifically for AI Chat to display cumulative, prefixed history."""
        # Note: We do *not* strip HTML tags here, as we assume chat output is plain text.
        self.output_text_area.config(state='normal')
        self.output_text_area.delete("1.0", tk.END)
        self.output_text_area.insert(tk.END, text)
        self.output_text_area.config(state='disabled')

    # Existing function for translation output (now used only by perform_translation)
    def _update_output(self, text):
        # Strip HTML tags before displaying the text (necessary for translation function)
        text = self._strip_html_tags(text)

        self.output_text_area.config(state='normal')
        self.output_text_area.delete("1.0", tk.END)
        self.output_text_area.insert(tk.END, text)
        self.output_text_area.config(state='disabled')

    def copy_translation(self):
        self.output_text_area.config(state='normal')
        full_combined_text = self.output_text_area.get("1.0", tk.END).strip()
        self.output_text_area.config(state='disabled')
        text_to_copy = ""
        # Updated marker to capture the full block containing Tu, Flirty, and Vous form (as per Fix 1's combined output)
        improved_translation_marker = "Improved Translation (Tu/Flirty/Vous Combined):"
        original_marker = "Improved Translation:" # Fallback for existing content if new label is not used

        # Check if we are currently displaying a chat session (no markers)
        if improved_translation_marker not in full_combined_text and "Human:" in full_combined_text and "Jessica:" in full_combined_text:
            messagebox.showwarning("Mode Warning", "Currently displaying AI Chat history. Use standard Copy-Paste (right-click) for chat text.")
            return

        start_index = -1
        if improved_translation_marker in full_combined_text:
            start_index = full_combined_text.rfind(improved_translation_marker)
            # Find start of the content after the marker
            text_to_copy = full_combined_text[start_index + len(improved_translation_marker):].strip()
        elif original_marker in full_combined_text:
            start_index = full_combined_text.rfind(original_marker)
            text_to_copy = full_combined_text[start_index + len(original_marker):].strip()

        if text_to_copy:
            if text_to_copy.startswith('\n'): text_to_copy = text_to_copy.lstrip('\n')
            self.master.clipboard_clear()
            self.master.clipboard_append(text_to_copy)
            messagebox.showinfo("Copied!", "Improved translated text (including Vous form and comment) copied to clipboard!")
        else: messagebox.showwarning("Empty", "No improved text to copy!")

    def _check_queue(self):
        """Check the queue for results from the worker threads."""
        try:
            while not self.result_queue.empty():
                result_type, data = self.result_queue.get_nowait()
                if result_type == 'translation':
                    self._update_output(data)
                elif result_type == 'chat':
                    self._update_output_with_history(data)
                    self.input_text_area.delete("1.0", tk.END)
                elif result_type == 'error':
                    self._update_output(f"ERROR:\n{data}")
                    messagebox.showerror("Processing Error", data)

                # Re-enable UI now that this task is done
                self._set_ui_state(True)
        except queue.Empty:
            # If the queue is empty, it might mean the task is still running.
            # We'll check again later.
            is_still_busy = any(t.is_alive() for t in threading.enumerate() if t.daemon)
            if not is_still_busy:
                self._set_ui_state(True)
            else:
                self.master.after(100, self._check_queue) # Continue checking

    def _set_ui_state(self, enabled):
        """Enable or disable the main action buttons."""
        state = tk.NORMAL if enabled else tk.DISABLED
        self.translate_to_french_button.config(state=state)
        self.translate_to_english_button.config(state=state)
        self.translate_to_italian_button.config(state=state)
        self.ai_chat_button.config(state=state)

        if enabled:
            self.clear_input_button.config(bg=self.clear_input_button_original_bg,
                                           fg=self.clear_input_button_original_fg)
        else:
            self.clear_input_button.config(bg="red", fg="white")
        self.master.update_idletasks()

if __name__ == "__main__":
    root = tk.Tk()
    app = TranslatorApp(root)
    root.mainloop()
