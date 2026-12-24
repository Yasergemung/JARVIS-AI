
/* =========================================================
   JARVIS - VOICE CORE 8.1
   GROQ AI BRAIN + SILMA NEURAL TTS
   ARABIC VOICE ENGINE
   CONTINUOUS CONVERSATION SYSTEM
   IMPROVED TTS ERROR DIAGNOSTICS
   ========================================================= */

const $ = (id) => document.getElementById(id);

const listenBtn = $("listenBtn");
const stopBtn = $("stopBtn");
const textToggle = $("textToggle");
const textBox = $("textBox");
const sendBtn = $("sendBtn");
const userInput = $("userInput");

const voiceStatus = $("voiceStatus");
const aiStatus = $("aiStatus");
const voiceIndicator = $("voiceIndicator");
const responseText = $("responseText");
const mainMessage = $("mainMessage");
const subMessage = $("subMessage");
const infoWindow = $("infoWindow");
const core = $("core");
const clock = $("clock");

const CONVERSATION_ID = "yasser-main";

let recognition = null;

let listening = false;
let recognitionRunning = false;
let speaking = false;
let processing = false;

let restartTimer = null;
let restartDelay = 1000;

let requestController = null;

let speechController = null;
let currentAudio = null;
let activeSpeechFinish = null;
let speechSessionId = 0;

document.addEventListener("DOMContentLoaded", initializeJarvis);


/* ---------------- INITIALIZATION ---------------- */

function initializeJarvis() {
    setText(aiStatus, "CONNECTING");
    setText(voiceStatus, "STANDBY");
    setText(mainMessage, "JARVIS ONLINE");
    setText(subMessage, "READY FOR YOUR COMMANDS");

    updateClock();

    window.setInterval(updateClock, 1000);

    checkServer();
    loadScheduledCalls();
    setupSpeechRecognition();
}

function setText(element, value) {
    if (element) {
        element.textContent = value;
    }
}

function updateClock() {
    if (!clock) return;

    clock.textContent = new Date().toLocaleTimeString(
        "en-GB",
        { hour12: false }
    );
}


/* ---------------- SERVER CONNECTION ---------------- */

async function checkServer() {
    try {
        const response = await fetch("/api/status");

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        setText(aiStatus, "CONNECTED");

        showInformation(
            "SYSTEM CONNECTION",
            "JARVIS SERVER CONNECTED",
            JSON.stringify(data, null, 2)
        );

    } catch (error) {
        setText(aiStatus, "OFFLINE");
        console.error("Server error:", error);
    }
}


/* ---------------- SPEECH RECOGNITION ---------------- */

function setupSpeechRecognition() {
    const SpeechRecognition =
        window.SpeechRecognition ||
        window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
        setText(voiceStatus, "UNSUPPORTED");
        setText(voiceIndicator, "USE CHROME OR EDGE");

        if (listenBtn) {
            listenBtn.disabled = true;
        }

        return;
    }

    recognition = new SpeechRecognition();

    recognition.lang = "ar-EG";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
        recognitionRunning = true;
        restartDelay = 1000;

        setText(voiceStatus, "LISTENING");
        setText(voiceIndicator, "JARVIS IS LISTENING");

        if (listenBtn) {
            listenBtn.textContent = "🎙 LISTENING...";
        }

        if (core) {
            core.classList.add("active");
        }
    };

    recognition.onresult = (event) => {
        let finalText = "";

        for (
            let i = event.resultIndex;
            i < event.results.length;
            i++
        ) {
            const result = event.results[i];

            const transcript =
                result[0]?.transcript?.trim() || "";

            if (!result.isFinal) {
                if (transcript) {
                    setText(
                        voiceIndicator,
                        "HEARING: " + transcript
                    );
                }

                continue;
            }

            finalText += transcript + " ";
        }

        finalText = finalText.trim();

        if (
            finalText &&
            listening &&
            !speaking &&
            !processing
        ) {
            processVoiceCommand(finalText);
        }
    };

    recognition.onerror = (event) => {
        console.warn("Speech error:", event.error);

        const messages = {
            "not-allowed": "MICROPHONE PERMISSION BLOCKED",
            "service-not-allowed": "SPEECH SERVICE BLOCKED",
            "no-speech": "NO SPEECH DETECTED",
            "audio-capture": "MICROPHONE NOT FOUND",
            "network": "SPEECH NETWORK ERROR",
            "aborted": "VOICE SESSION INTERRUPTED"
        };

        setText(
            voiceIndicator,
            messages[event.error] || event.error
        );

        if (
            event.error === "not-allowed" ||
            event.error === "service-not-allowed"
        ) {
            listening = false;

            setText(voiceStatus, "MIC BLOCKED");

            updateListenButton();
        }
    };

    recognition.onend = () => {
        recognitionRunning = false;

        if (
            listening &&
            !speaking &&
            !processing
        ) {
            scheduleRecognitionRestart();

        } else if (!listening) {
            setText(voiceStatus, "STANDBY");
        }
    };
}


/* ---------------- LISTENING CONTROL ---------------- */

function startListening() {
    if (!recognition) {
        setText(
            voiceIndicator,
            "VOICE RECOGNITION UNAVAILABLE"
        );

        return;
    }

    if (listening) return;

    listening = true;

    setText(voiceStatus, "STARTING");

    setText(
        voiceIndicator,
        "CONVERSATION MODE ACTIVATED"
    );

    startRecognition();
}

function startRecognition() {
    if (
        !recognition ||
        !listening ||
        recognitionRunning ||
        speaking ||
        processing
    ) {
        return;
    }

    try {
        recognition.start();

    } catch (error) {
        console.warn("Recognition start error:", error);

        scheduleRecognitionRestart();
    }
}

function scheduleRecognitionRestart() {
    window.clearTimeout(restartTimer);

    if (
        !listening ||
        speaking ||
        processing
    ) {
        return;
    }

    restartTimer = window.setTimeout(() => {
        startRecognition();
    }, restartDelay);

    restartDelay = Math.min(
        restartDelay * 1.5,
        5000
    );
}

function pauseRecognition() {
    window.clearTimeout(restartTimer);

    if (recognition && recognitionRunning) {
        try {
            recognition.stop();
        } catch (_) {}
    }
}

function stopListening() {
    listening = false;

    window.clearTimeout(restartTimer);

    pauseRecognition();

    if (requestController) {
        requestController.abort();
        requestController = null;
    }

    stopSpeech();

    speaking = false;

    setText(voiceStatus, "STANDBY");

    setText(
        voiceIndicator,
        "VOICE SYSTEM STANDBY"
    );

    updateListenButton();

    if (core) {
        core.classList.remove("active");
    }
}

function updateListenButton() {
    if (!listenBtn) return;

    listenBtn.textContent = listening
        ? "🎙 LISTENING..."
        : "🎙 ACTIVATE VOICE";
}


/* ---------------- TEXT NORMALIZATION ---------------- */

function normalizeArabic(value) {
    return String(value || "")
        .toLowerCase()
        .replace(/[ًٌٍَُِّْـ]/g, "")
        .replace(/[؟?،,.!]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
}


/* ---------------- COMMAND PROCESSING ---------------- */

function processVoiceCommand(command) {
    const original = String(command || "").trim();

    if (!original || processing || speaking) {
        return;
    }

    console.log("JARVIS heard:", original);

    showInformation(
        "VOICE INPUT",
        original,
        "VOICE RECOGNITION"
    );

    const request = normalizeArabic(original);

    if (
        request.includes("انهاء المحادثة") ||
        request.includes("وضع الاستعداد") ||
        request.includes("ادخل وضع الاستعداد")
    ) {
        stopListening();

        speak(
            "تم إنهاء المحادثة. سأنتقل إلى وضع الاستعداد."
        );

        return;
    }

    if (
        request.includes("توقف عن الاستماع") ||
        request.includes("ايقاف الاستماع")
    ) {
        stopListening();
        return;
    }

    askJarvisAI(original);
}


/* ---------------- GROQ AI BRAIN ---------------- */

async function askJarvisAI(message) {
    if (processing || !message.trim()) {
        return;
    }

    processing = true;

    pauseRecognition();

    setText(voiceStatus, "THINKING...");
    setText(aiStatus, "AI PROCESSING");

    setText(
        voiceIndicator,
        "JARVIS IS THINKING"
    );

    showInformation(
        "JARVIS AI",
        message,
        "PROCESSING YOUR REQUEST"
    );

    const controller = new AbortController();
    requestController = controller;

    try {
        const response = await fetch("/api/chat", {
            method: "POST",

            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },

            signal: controller.signal,

            body: JSON.stringify({
                conversation_id: CONVERSATION_ID,
                message: message
            })
        });

        const data = await response.json();

        if (!response.ok) {
            const errorMessage =
                typeof data.detail === "string"
                    ? data.detail
                    : JSON.stringify(
                        data.detail || data
                    );

            throw new Error(errorMessage);
        }

        if (
            !data.reply ||
            !data.reply.trim()
        ) {
            throw new Error("EMPTY AI RESPONSE");
        }

        showInformation(
            "JARVIS RESPONSE",
            data.reply,
            "GROQ AI CONNECTED"
        );

        setText(responseText, data.reply);
        setText(aiStatus, "CONNECTED");

        await speak(data.reply);

    } catch (error) {
        console.error("AI error:", error);

        if (error.name !== "AbortError") {
            setText(aiStatus, "AI ERROR");
            setText(voiceStatus, "ERROR");

            showInformation(
                "SYSTEM ERROR",
                error.message,
                "AI REQUEST FAILED"
            );

            if (listening) {
                await speak(
                    "عذرًا يا مهندس ياسر، حدث خطأ أثناء معالجة طلبك."
                );
            }
        }

    } finally {
        if (requestController === controller) {
            requestController = null;
        }

        processing = false;

        if (listening && !speaking) {
            scheduleRecognitionRestart();

        } else if (!listening) {
            setText(voiceStatus, "STANDBY");
        }
    }
}


/* ---------------- SILMA NEURAL SPEECH ENGINE ---------------- */

async function speak(message) {
    const text = String(message || "").trim();

    if (!text) return;

    const sessionId = ++speechSessionId;

    cancelCurrentAudio();

    speaking = true;

    pauseRecognition();

    speechController = new AbortController();

    setText(voiceStatus, "GENERATING VOICE");

    setText(
        voiceIndicator,
        "SILMA NEURAL VOICE GENERATING"
    );

    try {
        const response = await fetch("/api/tts", {
            method: "POST",

            headers: {
                "Content-Type": "application/json",
                "Accept": "application/json"
            },

            signal: speechController.signal,

            body: JSON.stringify({
                text: text
            })
        });

        // IMPROVED ERROR DIAGNOSTICS
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));

            console.error("TTS SERVER ERROR:", errorData);

            throw new Error(
                `TTS HTTP ERROR: ${response.status} | ` +
                JSON.stringify(errorData)
            );
        }

        const data = await response.json();

        if (!data.success || !data.audio_url) {
            throw new Error(
                data.detail || "SILMA AUDIO URL MISSING"
            );
        }

        if (sessionId !== speechSessionId) {
            return;
        }

        const audioUrl = new URL(
            data.audio_url,
            window.location.origin
        ).href;

        const audio = new Audio(audioUrl);

        currentAudio = audio;
        audio.preload = "auto";
        audio.volume = 1;

        setText(voiceStatus, "SPEAKING");

        setText(
            voiceIndicator,
            "JARVIS SILMA NEURAL VOICE SPEAKING"
        );

        if (core) {
            core.classList.add("active");
        }

        await new Promise((resolve) => {
            let completed = false;

            function finish() {
                if (completed) return;

                completed = true;

                audio.onended = null;
                audio.onerror = null;
                audio.onabort = null;

                if (currentAudio === audio) {
                    currentAudio = null;
                }

                resolve();
            }

            activeSpeechFinish = finish;

            audio.onended = finish;

            audio.onerror = () => {
                console.error("SILMA audio playback error");
                finish();
            };

            audio.onabort = finish;

            if (sessionId !== speechSessionId) {
                finish();
                return;
            }

            audio.play().catch((error) => {
                console.error(
                    "Audio playback blocked:",
                    error
                );

                setText(
                    voiceIndicator,
                    "AUDIO PLAYBACK FAILED"
                );

                finish();
            });
        });

    } catch (error) {
        if (error.name !== "AbortError") {
            console.error("SILMA TTS error:", error);

            setText(
                voiceIndicator,
                "SILMA VOICE ERROR"
            );

            showInformation(
                "VOICE SYSTEM ERROR",
                error.message,
                "CHECK SILMA CONNECTION"
            );
        }

    } finally {
        if (sessionId === speechSessionId) {
            speaking = false;

            speechController = null;
            activeSpeechFinish = null;

            if (core) {
                core.classList.remove("active");
            }

            if (listening && !processing) {
                scheduleRecognitionRestart();

            } else if (!listening) {
                setText(voiceStatus, "STANDBY");
            }
        }
    }
}


/* ---------------- AUDIO STOP CONTROL ---------------- */

function cancelCurrentAudio() {
    if (speechController) {
        speechController.abort();
        speechController = null;
    }

    if (currentAudio) {
        const audio = currentAudio;

        currentAudio = null;

        audio.pause();
        audio.removeAttribute("src");
        audio.load();
    }

    if (activeSpeechFinish) {
        const finish = activeSpeechFinish;
        activeSpeechFinish = null;
        finish();
    }
}

function stopSpeech() {
    speechSessionId++;

    cancelCurrentAudio();

    speaking = false;
}


/* ---------------- INFORMATION WINDOWS ---------------- */

function showInformation(
    title,
    message,
    details = ""
) {
    if (!infoWindow) return;

    infoWindow.replaceChildren();

    const heading = document.createElement("h4");

    heading.textContent = title;

    const content = document.createElement("p");

    content.textContent = message;

    const detail = document.createElement("div");

    detail.className = "small-text";

    detail.textContent = details;

    infoWindow.append(
        heading,
        content,
        detail
    );
}


/* ---------------- SCHEDULED CALLS ---------------- */

async function loadScheduledCalls() {
    try {
        const response = await fetch("/api/calls");

        if (!response.ok) {
            throw new Error(
                `HTTP ${response.status}`
            );
        }

        const calls = await response.json();

        showInformation(
            "SCHEDULED CALLS",
            `NUMBER OF SAVED APPOINTMENTS: ${calls.length}`,
            "SCHEDULE SERVICE CONNECTED"
        );

    } catch (error) {
        console.error("Schedule error:", error);
    }
}


/* ---------------- TEXT INPUT ---------------- */

if (textToggle && textBox) {
    textToggle.addEventListener("click", () => {
        textBox.classList.toggle("hidden");

        textToggle.textContent =
            textBox.classList.contains("hidden")
                ? "OPEN TEXT INPUT"
                : "CLOSE TEXT INPUT";
    });
}

if (sendBtn) {
    sendBtn.addEventListener(
        "click",
        sendTextCommand
    );
}

if (userInput) {
    userInput.addEventListener(
        "keydown",
        (event) => {
            if (event.key === "Enter") {
                sendTextCommand();
            }
        }
    );
}

function sendTextCommand() {
    if (!userInput) return;

    const command = userInput.value.trim();

    if (!command || processing) return;

    userInput.value = "";

    askJarvisAI(command);
}


/* ---------------- BUTTONS ---------------- */

if (listenBtn) {
    listenBtn.addEventListener(
        "click",
        startListening
    );
}

if (stopBtn) {
    stopBtn.addEventListener(
        "click",
        stopListening
    );
}
