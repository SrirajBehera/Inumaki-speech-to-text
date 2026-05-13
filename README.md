# Inumaki: Production-Grade Streaming Dictation Engine

A high-performance, multi-threaded streaming speech-to-text engine for macOS (Codename: **cursedspeech start**). This system provides a "Wispr-like" experience: real-time feedback through a frosted-glass HUD, smart semantic endpointing, and a final "High-Fidelity" pass integrated with local LLMs (Ollama) for professional text repair.

## 🚀 Key Features

*   **⚡️ Ultra-Low Latency Streaming**: Provides sub-500ms visual feedback using `faster-whisper` (CTranslate2) with optimized beam search.
*   **🧠 2-Pass Architecture**:
    *   **Pass 1 (Streaming)**: Aggressive, fast transcription for immediate UI feedback.
    *   **Pass 2 (Final)**: High-accuracy transcription (larger beam size) triggered upon stopping, ensuring 100% precision.
*   **🎨 macOS Native HUD**: A premium, frosted-glass (`NSPanel`) overlay that stays above all windows (including fullscreen apps). Features a vertical scrollbar for long dictations and real-time status flags.
*   **🪄 AI Text Repair**: Integrated with local **Ollama (Mistral 7B)** to automatically fix grammar, remove filler words ("um", "uh"), and execute semantic commands (e.g., *"Make this a professional email"*).
*   **↩️ Semantic Editing**: Voice-activated commands. Say *"Undo that"* or *"Scratch that"* to instantly wipe the current buffer and backspace the text from your editor.
*   **📉 Stability Window & Reconciliation**: Advanced suffix-matching algorithm prevents "runaway backspacing" by only allowing corrections within a sliding 200-character window.
*   **📡 Smart Endpointing**: Automatically detects natural pauses in speech (>600ms) to commit text and clear the audio buffer, keeping the system responsive during long sessions.
*   **💾 Cross-Session Memory**: Persists the last 50 words to disk, using them as an `initial_prompt` for the next session to maintain context and improve acronym recognition.
*   **🛡️ Thread-Safe & Robust**: Mutex-protected VAD and transcription engines prevent concurrency crashes (SIGTRAP/Segfaults) on Apple Silicon.

---

## 🏗 Deep-Dive Architecture

Inumaki is designed as a distributed pipeline of specialized engines, each running in a thread-safe environment to handle the heavy computational load of neural network inference alongside low-latency UI updates.

### 1. The Concurrency Model
The system leverages a specialized multi-threading architecture to prevent "Inference Lag" from freezing the macOS event loop:
- **Audio Capture Thread**: A high-priority thread using `PyAudio` that streams 16kHz mono PCM data into a thread-safe `collections.deque`.
- **Inference Thread**: A dedicated worker that manages the `faster-whisper` CTranslate2 backend. It uses a `threading.Lock` to ensure that partial "Streaming" passes and the "Final" pass never collide on the GPU/Neural Engine.
- **HUD Main Thread**: Uses `PyObjC` to communicate directly with the AppKit/Cocoa layer. All HUD updates are dispatched via `performSelectorOnMainThread` to guarantee UI stability.

### 2. The 2-Pass Transcription Flow
1.  **Partial Pass (The "Fast" Pass)**: Every 400ms, the engine takes the current audio buffer and runs a `beam_size=1` transcription. This is highly volatile but provides the "Live" feel.
2.  **The Stability Window**: The `CorrectionEngine` compares the new partial text with what was previously typed. It uses a **Longest Common Suffix** algorithm to identify exactly how many characters have changed. If the change is within the `STABILITY_THRESHOLD`, it uses AppleScript to backspace and "repair" the text in real-time.
3.  **Final Pass (The "Accurate" Pass)**: When you release the hotkey, the streaming loop is killed. The engine takes the *entire* high-resolution recording and runs a `beam_size=5` pass with `condition_on_previous_text=False`. This eliminates the hallucinations often found in streaming models.

### 3. Semantic Command Logic
The engine monitors the transcription stream for specific keyword tokens (e.g., "undo that"). When detected:
- The `CorrectionEngine` immediately issues a hardware-level backspace command for the length of the *last committed segment*.
- The audio buffer is wiped to prevent the model from re-transcribing the retracted speech.

### 4. AI Repair Layer
Once the Final Pass is complete, the text is piped into a local `Ollama` instance.
- **Context Injection**: The LLM is fed a system prompt that defines it as a dictation assistant.
- **Instruction Parsing**: If the transcribed text contains a phrase like "format this as a list", the LLM executes the transformation before the final text is injected into the user's active application.

---

## 📦 Installation & Setup

### Prerequisites
*   **macOS**: Required for HUD and AppleScript injection.
*   **Python 3.13+**
*   **Ollama**: Install and run `ollama pull mistral` for AI Repair.
*   **ffmpeg**: Required for audio processing (`brew install ffmpeg`).

### Setup
1.  **Clone the repo**:
    ```bash
    git clone https://github.com/your-username/inumaki.git
    cd inumaki
    ```
2.  **Create Venv & Install Dependencies**:
    ```bash
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    ```
3.  **Register the `cursedspeech` command**:
    ```bash
    pip install -e .
    ```
    This installs Inumaki as an editable package and wires up the `cursedspeech` CLI entry point into your venv.
4.  **Permissions**: Ensure your Terminal/IDE has **Microphone** and **Accessibility** (for text injection) permissions in macOS System Settings.

---

## ⌨️ Usage

### Running the App
```bash
# Standard mode: Streaming + Final Injection
cursedspeech start

# Final-Only mode: Only injects text when you stop (ideal for long-form dictation + LLM)
cursedspeech start --final-only
```

### Controls
*   **Toggle Recording**: `Ctrl + Shift + T` (Global Hotkey).
*   **Menu Bar**:
    *   `⚡️ Live Streaming`: Toggle real-time typing.
    *   `🧠 LLM Text Repair`: Toggle Ollama post-processing.
*   **Voice Commands**:
    *   *"Scratch that"* / *"Undo that"*: Deletes the current phrase.
    *   *"New line"* / *"New paragraph"*: Injects whitespace.

---

## 📂 Project Structure
- `app.py`: Central orchestrator; manages `rumps` and life-cycle.
- `streaming_engine.py`: High-speed partial transcription loop.
- `correction_engine.py`: Text reconciliation and backspace logic.
- `vad.py`: Thread-safe Silero VAD implementation.
- `overlay.py`: macOS-native HUD using AppKit/Cocoa.
- `llm.py`: Ollama API integration.
- `injector.py`: AppleScript-based keystroke injection.
- `context_memory.py`: Cross-session dictation context.

---

## 🤝 Contributing
Nuance and stability are the priorities. When modifying the inference layers, ensure that `transcription_lock` is respected to prevent CTranslate2 threading conflicts on Apple Silicon.

---
*Built with ❤️ for ultra-fast, semantic dictation.*
