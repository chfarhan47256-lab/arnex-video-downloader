import ipaddress
import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from urllib.parse import urlparse
from flask import Flask, jsonify, render_template_string, request, send_file
import yt_dlp

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 250 * 1024 * 1024  # 250 MB upload limit

ALLOWED_HOSTS = (
    "youtube.com", "youtu.be", "tiktok.com", "instagram.com",
    "facebook.com", "fb.watch"
)
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"


def validate_video_url(raw_url):
    """Accept only public HTTP(S) URLs from the platforms advertised by this app."""
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Please enter a valid http/https video URL.")
    host = parsed.hostname.lower().rstrip(".")
    if not any(host == domain or host.endswith("." + domain) for domain in ALLOWED_HOSTS):
        raise ValueError("Supported links: YouTube, TikTok, Instagram and Facebook.")
    try:
        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])
            if not ip.is_global:
                raise ValueError("Private or local network URLs are not allowed.")
    except socket.gaierror:
        raise ValueError("Could not resolve the video website. Please try again.")


def cleanup_after_response(response, folder):
    response.call_on_close(lambda: shutil.rmtree(folder, ignore_errors=True))
    return response

HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Arnex Video Downloader</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg: #0c0f14;
            --card: #151a23;
            --card-hover: #1a2130;
            --border: #2a3344;
            --primary: #3b82f6;
            --primary-dark: #2563eb;
            --text: #e8eef7;
            --muted: #8b9bb4;
            --purple: #a78bfa;
            --success: #22c55e;
        }

        * { margin: 0; padding: 0; box-sizing: border-box; }

        body {
            font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
        }

        a { color: inherit; text-decoration: none; }

        header {
            position: sticky;
            top: 0;
            z-index: 100;
            background: rgba(12, 15, 20, 0.92);
            backdrop-filter: blur(10px);
            border-bottom: 1px solid var(--border);
        }

        .container {
            max-width: 1080px;
            margin: 0 auto;
            padding: 0 20px;
        }

        .header-content {
            display: flex;
            align-items: center;
            justify-content: space-between;
            height: 64px;
        }

        .logo {
            display: flex;
            align-items: center;
            gap: 10px;
            font-weight: 700;
            font-size: 1.3rem;
        }

        .logo span { color: var(--primary); }

        .nav {
            display: flex;
            gap: 28px;
            font-size: 0.92rem;
            font-weight: 500;
            color: var(--muted);
        }

        .nav a:hover { color: var(--text); }

        .hero {
            padding: 70px 0 50px;
            text-align: center;
        }

        .hero h1 {
            font-size: 2.6rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            margin-bottom: 14px;
        }

        .hero p {
            color: var(--muted);
            font-size: 1.1rem;
            max-width: 520px;
            margin: 0 auto 36px;
        }

        .platform-tags {
            display: flex;
            justify-content: center;
            gap: 10px;
            flex-wrap: wrap;
            margin-bottom: 40px;
        }

        .tag {
            background: var(--card);
            border: 1px solid var(--border);
            padding: 6px 14px;
            border-radius: 50px;
            font-size: 0.85rem;
            color: var(--muted);
        }

        .download-box, .convert-box {
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 28px;
            max-width: 680px;
            margin: 0 auto 30px;
        }

        .section-label {
            font-size: 0.85rem;
            font-weight: 600;
            color: var(--muted);
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 16px;
            text-align: left;
        }

        .input-group {
            display: flex;
            gap: 10px;
        }

        .input-group input[type="text"] {
            flex: 1;
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 14px 16px;
            color: var(--text);
            font-size: 0.95rem;
            outline: none;
            transition: border-color 0.2s;
        }

        .input-group input[type="text"]:focus {
            border-color: var(--primary);
        }

        .input-group button, .convert-btn {
            background: var(--primary);
            color: white;
            border: none;
            border-radius: 10px;
            padding: 0 24px;
            font-weight: 600;
            font-size: 0.95rem;
            cursor: pointer;
            transition: background 0.2s;
            height: 48px;
        }

        .input-group button:hover:not(:disabled),
        .convert-btn:hover:not(:disabled) {
            background: var(--primary-dark);
        }

        .input-group button:disabled,
        .convert-btn:disabled {
            opacity: 0.65;
            cursor: not-allowed;
        }

        .status {
            margin-top: 18px;
            min-height: 24px;
            font-size: 0.95rem;
            color: #fbbf24;
            text-align: center;
            font-weight: 500;
        }

        .loader {
            display: none;
            width: 28px;
            height: 28px;
            border: 3px solid var(--border);
            border-top-color: var(--primary);
            border-radius: 50%;
            animation: spin 0.7s linear infinite;
            margin: 12px auto 0;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        .result {
            display: none;
            margin-top: 28px;
            text-align: left;
        }

        .video-info {
            display: flex;
            gap: 18px;
            margin-bottom: 24px;
            padding-bottom: 20px;
            border-bottom: 1px solid var(--border);
        }

        .video-info img {
            width: 180px;
            height: 102px;
            object-fit: cover;
            border-radius: 10px;
            background: var(--bg);
            flex-shrink: 0;
        }

        .video-info h3 {
            font-size: 1.05rem;
            font-weight: 600;
            margin-bottom: 6px;
            line-height: 1.4;
        }

        .meta {
            font-size: 0.85rem;
            color: var(--muted);
        }

        .options {
            display: flex;
            flex-direction: column;
            gap: 10px;
        }

        .option {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 14px 16px;
            cursor: pointer;
            transition: all 0.2s;
            font-family: inherit;
            color: var(--text);
            width: 100%;
            text-align: left;
        }

        .option:hover {
            border-color: var(--primary);
            background: var(--card-hover);
        }

        .option.audio:hover {
            border-color: var(--purple);
        }

        .option-left {
            display: flex;
            flex-direction: column;
            gap: 2px;
        }

        .option-title {
            font-weight: 600;
            font-size: 0.95rem;
        }

        .option-desc {
            font-size: 0.82rem;
            color: var(--muted);
        }

        .option-size {
            font-size: 0.88rem;
            color: var(--muted);
            font-weight: 500;
        }

        /* Convert Box Styles */
        .file-upload-area {
            border: 2px dashed var(--border);
            border-radius: 12px;
            padding: 30px 20px;
            text-align: center;
            background: var(--bg);
            transition: all 0.2s;
            cursor: pointer;
            position: relative;
        }

        .file-upload-area:hover,
        .file-upload-area.dragover {
            border-color: var(--primary);
            background: rgba(59, 130, 246, 0.05);
        }

        .file-upload-area input[type="file"] {
            position: absolute;
            inset: 0;
            opacity: 0;
            cursor: pointer;
        }

        .upload-icon {
            font-size: 2rem;
            margin-bottom: 10px;
            color: var(--muted);
        }

        .upload-text {
            font-size: 0.95rem;
            color: var(--muted);
            margin-bottom: 6px;
        }

        .upload-hint {
            font-size: 0.82rem;
            color: #64748b;
        }

        .selected-file {
            margin-top: 16px;
            font-size: 0.9rem;
            color: var(--success);
            display: none;
        }

        .convert-actions {
            margin-top: 20px;
            display: flex;
            justify-content: center;
        }

        section {
            padding: 70px 0;
        }

        .section-title {
            text-align: center;
            font-size: 1.7rem;
            font-weight: 700;
            margin-bottom: 40px;
        }

        .features-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
            gap: 20px;
        }

        .feature {
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 26px 22px;
        }

        .feature h4 {
            font-size: 1.05rem;
            margin-bottom: 8px;
        }

        .feature p {
            font-size: 0.9rem;
            color: var(--muted);
        }

        .support-box {
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 36px;
            max-width: 560px;
            margin: 0 auto;
            text-align: center;
        }

        .support-box p {
            color: var(--muted);
            margin-bottom: 24px;
        }

        .contact-item {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            margin-bottom: 14px;
            font-size: 1rem;
        }

        .contact-item a {
            color: var(--primary);
            font-weight: 500;
        }

        .contact-item a:hover {
            text-decoration: underline;
        }

        .faq-list {
            max-width: 700px;
            margin: 0 auto;
        }

        .faq-item {
            border: 1px solid var(--border);
            border-radius: 12px;
            margin-bottom: 12px;
            overflow: hidden;
            background: var(--card);
        }

        .faq-question {
            width: 100%;
            text-align: left;
            background: none;
            border: none;
            color: var(--text);
            font-family: inherit;
            font-size: 0.98rem;
            font-weight: 600;
            padding: 18px 20px;
            cursor: pointer;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .faq-question:hover {
            background: var(--card-hover);
        }

        .faq-answer {
            display: none;
            padding: 0 20px 18px;
            font-size: 0.92rem;
            color: var(--muted);
            line-height: 1.6;
        }

        .faq-item.active .faq-answer {
            display: block;
        }

        .faq-item.active .faq-question span {
            transform: rotate(45deg);
        }

        .faq-question span {
            font-size: 1.4rem;
            transition: transform 0.2s;
            color: var(--muted);
        }

        footer {
            border-top: 1px solid var(--border);
            padding: 28px 0;
            text-align: center;
            font-size: 0.88rem;
            color: var(--muted);
        }

        @media (max-width: 640px) {
            .hero h1 { font-size: 1.9rem; }
            .input-group { flex-direction: column; }
            .input-group button { padding: 14px; height: auto; }
            .video-info { flex-direction: column; }
            .video-info img { width: 100%; height: 180px; }
            .nav { display: none; }
        }
    </style>
</head>
<body>
    <header>
        <div class="container header-content">
            <div class="logo">Arnex <span>Downloader</span></div>
            <nav class="nav">
                <a href="#features">Features</a>
                <a href="#support">Support</a>
                <a href="#faq">FAQ</a>
            </nav>
        </div>
    </header>

    <main>
        <section class="hero" id="top">
            <div class="container">
                <h1>Download Videos Easily</h1>
                <p>Fast and free video & audio downloader for YouTube, TikTok, Instagram and Facebook.</p>

                <div class="platform-tags">
                    <div class="tag">YouTube</div>
                    <div class="tag">TikTok</div>
                    <div class="tag">Instagram</div>
                    <div class="tag">Facebook</div>
                </div>

                <!-- Online Video Downloader -->
                <div class="download-box" id="downloadBox">
                    <div class="section-label">Online Video Downloader</div>
                    <div class="input-group">
                        <input type="text" id="urlInput" placeholder="Paste video link here..." autocomplete="off">
                        <button id="fetchBtn" onclick="fetchInfo()">Search</button>
                    </div>

                    <div class="status" id="status"></div>
                    <div class="loader" id="loader"></div>

                    <div class="result" id="result">
                        <div class="video-info">
                            <img id="thumb" src="" alt="Thumbnail">
                            <div>
                                <h3 id="title"></h3>
                                <div class="meta">
                                    <span id="platform"></span> • <span id="duration"></span>
                                </div>
                            </div>
                        </div>

                        <div class="options">
                            <button class="option" onclick="startDownload('best')">
                                <div class="option-left">
                                    <div class="option-title">Best Quality</div>
                                    <div class="option-desc">Highest available quality</div>
                                </div>
                                <div class="option-size" id="size-best">—</div>
                            </button>

                            <button class="option" onclick="startDownload('1080p')">
                                <div class="option-left">
                                    <div class="option-title">1080p Full HD</div>
                                    <div class="option-desc">Full HD with audio</div>
                                </div>
                                <div class="option-size" id="size-1080p">—</div>
                            </button>

                            <button class="option" onclick="startDownload('720p')">
                                <div class="option-left">
                                    <div class="option-title">720p HD</div>
                                    <div class="option-desc">Good balance of quality & size</div>
                                </div>
                                <div class="option-size" id="size-720p">—</div>
                            </button>

                            <button class="option audio" onclick="startDownload('audio')">
                                <div class="option-left">
                                    <div class="option-title">Audio Only (MP3)</div>
                                    <div class="option-desc">192kbps high quality audio</div>
                                </div>
                                <div class="option-size" id="size-audio">—</div>
                            </button>
                        </div>
                    </div>
                </div>

                <!-- Video to MP3 Converter -->
                <div class="convert-box" id="convertBox">
                    <div class="section-label">Convert Video to MP3</div>
                    
                    <div class="file-upload-area" id="dropArea">
                        <input type="file" id="videoFile" accept="video/*,.mp4,.mkv,.avi,.mov,.webm,.flv" onchange="handleFileSelect(this)">
                        <div class="upload-icon">📁</div>
                        <div class="upload-text">Click to select video or drag & drop</div>
                        <div class="upload-hint">Supports MP4, MKV, AVI, MOV, WebM etc.</div>
                    </div>

                    <div class="selected-file" id="selectedFileName"></div>

                    <div class="convert-actions">
                        <button class="convert-btn" id="convertBtn" onclick="convertToMp3()" disabled>
                            Convert to MP3
                        </button>
                    </div>

                    <div class="status" id="convertStatus"></div>
                    <div class="loader" id="convertLoader"></div>
                </div>
            </div>
        </section>

        <section id="features">
            <div class="container">
                <h2 class="section-title">Features</h2>
                <div class="features-grid">
                    <div class="feature">
                        <h4>Multiple Platforms</h4>
                        <p>Download from YouTube, TikTok, Instagram, Facebook and many other supported sites.</p>
                    </div>
                    <div class="feature">
                        <h4>Quality Options</h4>
                        <p>Choose Best, 1080p, 720p or extract high quality MP3 audio according to your need.</p>
                    </div>
                    <div class="feature">
                        <h4>Video to MP3</h4>
                        <p>Upload any video from your computer and convert it to high quality MP3 instantly.</p>
                    </div>
                    <div class="feature">
                        <h4>No Registration</h4>
                        <p>No need to create an account. Just paste the link or upload video and download.</p>
                    </div>
                </div>
            </div>
        </section>

        <section id="support">
            <div class="container">
                <h2 class="section-title">Support</h2>
                <div class="support-box">
                    <p>Agar aapko koi masla ho ya koi sawal ho to neeche diye gaye details par rabta karein.</p>
                    <div class="contact-item">
                        <strong>Email:</strong>
                        <a href="mailto:ch.farhan47256@gmail.com">ch.farhan47256@gmail.com</a>
                    </div>
                    <div class="contact-item">
                        <strong>Phone:</strong>
                        <a href="tel:+923244747256">0324 4747256</a>
                    </div>
                </div>
            </div>
        </section>

        <section id="faq">
            <div class="container">
                <h2 class="section-title">Frequently Asked Questions</h2>
                <div class="faq-list">
                    <div class="faq-item">
                        <button class="faq-question" onclick="toggleFaq(this)">
                            Kaun si websites support karti hai?
                            <span>+</span>
                        </button>
                        <div class="faq-answer">
                            Currently YouTube, TikTok, Instagram aur Facebook fully supported hain. Kai aur platforms bhi kaam kar sakte hain.
                        </div>
                    </div>
                    <div class="faq-item">
                        <button class="faq-question" onclick="toggleFaq(this)">
                            Video to MP3 converter kaise use karein?
                            <span>+</span>
                        </button>
                        <div class="faq-answer">
                            Neeche wale box mein apni video file select karein (ya drag & drop karein), phir "Convert to MP3" button dabayein. Convert hone ke baad MP3 automatically download ho jayegi.
                        </div>
                    </div>
                    <div class="faq-item">
                        <button class="faq-question" onclick="toggleFaq(this)">
                            Kya yeh bilkul free hai?
                            <span>+</span>
                        </button>
                        <div class="faq-answer">
                            Haan, Arnex Video Downloader bilkul free hai. Koi hidden charges nahi hain.
                        </div>
                    </div>
                    <div class="faq-item">
                        <button class="faq-question" onclick="toggleFaq(this)">
                            Video download nahi ho rahi, kya karun?
                            <span>+</span>
                        </button>
                        <div class="faq-answer">
                            Link sahi paste kiya hai ya nahi check karein. Agar phir bhi masla ho to Support section mein email ya phone par contact karein.
                        </div>
                    </div>
                    <div class="faq-item">
                        <button class="faq-question" onclick="toggleFaq(this)">
                            Kya mere files save hote hain?
                            <span>+</span>
                        </button>
                        <div class="faq-answer">
                            Nahi. Hum aapki videos ya personal data store nahi karte. Process ke baad temporary files clean ho jati hain.
                        </div>
                    </div>
                </div>
            </div>
        </section>
    </main>

    <footer>
        <div class="container">
            © 2025 Arnex Video Downloader. All rights reserved.
        </div>
    </footer>

    <script>
        let currentUrl = "";
        let selectedFile = null;

        function scrollToDownloadBox() {
            const box = document.getElementById('downloadBox');
            if (box) {
                box.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }

        function scrollToConvertBox() {
            const box = document.getElementById('convertBox');
            if (box) {
                box.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }

        function toggleFaq(btn) {
            const item = btn.parentElement;
            const isActive = item.classList.contains('active');
            document.querySelectorAll('.faq-item').forEach(el => el.classList.remove('active'));
            if (!isActive) {
                item.classList.add('active');
            }
        }

        // ========== Online Downloader ==========
        async function fetchInfo() {
            const url = document.getElementById('urlInput').value.trim();
            if (!url) {
                document.getElementById('status').innerText = "Pehle video link paste karein.";
                scrollToDownloadBox();
                return;
            }

            currentUrl = url;
            document.getElementById('loader').style.display = 'block';
            document.getElementById('result').style.display = 'none';
            document.getElementById('status').innerText = 'Video ki maloomat hasil ki ja rahi hain...';
            document.getElementById('fetchBtn').disabled = true;

            scrollToDownloadBox();

            try {
                const res = await fetch('/info', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ url })
                });

                const data = await res.json();
                if (data.error) throw new Error(data.error);

                document.getElementById('thumb').src = data.thumbnail || '';
                document.getElementById('title').innerText = data.title;
                document.getElementById('platform').innerText = data.platform;
                document.getElementById('duration').innerText = data.duration;
                document.getElementById('size-best').innerText = data.sizes.best;
                document.getElementById('size-1080p').innerText = data.sizes['1080p'];
                document.getElementById('size-720p').innerText = data.sizes['720p'];
                document.getElementById('size-audio').innerText = data.sizes.audio;

                document.getElementById('result').style.display = 'block';
                document.getElementById('status').innerText = '';
                setTimeout(scrollToDownloadBox, 100);
            } catch (err) {
                document.getElementById('status').innerText = 'Error: ' + err.message;
            } finally {
                document.getElementById('loader').style.display = 'none';
                document.getElementById('fetchBtn').disabled = false;
            }
        }

        function startDownload(quality) {
            scrollToDownloadBox();
            document.getElementById('status').innerText = 'Download prepare ho raha hai, thora intezar karein...';

            setTimeout(() => {
                window.location.href = `/download?url=${encodeURIComponent(currentUrl)}&quality=${quality}`;
            }, 600);
        }

        // ========== Video to MP3 Converter ==========
        function handleFileSelect(input) {
            const file = input.files[0];
            if (!file) return;

            selectedFile = file;
            document.getElementById('selectedFileName').style.display = 'block';
            document.getElementById('selectedFileName').innerText = 'Selected: ' + file.name;
            document.getElementById('convertBtn').disabled = false;
            document.getElementById('convertStatus').innerText = '';
        }

        // Drag & Drop support
        const dropArea = document.getElementById('dropArea');
        
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
            dropArea.addEventListener(eventName, preventDefaults, false);
        });

        function preventDefaults(e) {
            e.preventDefault();
            e.stopPropagation();
        }

        ['dragenter', 'dragover'].forEach(eventName => {
            dropArea.addEventListener(eventName, () => dropArea.classList.add('dragover'), false);
        });

        ['dragleave', 'drop'].forEach(eventName => {
            dropArea.addEventListener(eventName, () => dropArea.classList.remove('dragover'), false);
        });

        dropArea.addEventListener('drop', function(e) {
            const dt = e.dataTransfer;
            const files = dt.files;
            if (files.length > 0) {
                document.getElementById('videoFile').files = files;
                handleFileSelect(document.getElementById('videoFile'));
            }
        });

        async function convertToMp3() {
            if (!selectedFile) {
                document.getElementById('convertStatus').innerText = 'Pehle video file select karein.';
                return;
            }

            const formData = new FormData();
            formData.append('video', selectedFile);

            document.getElementById('convertBtn').disabled = true;
            document.getElementById('convertLoader').style.display = 'block';
            document.getElementById('convertStatus').innerText = 'Video convert ho rahi hai, please wait...';
            scrollToConvertBox();

            try {
                const res = await fetch('/convert', {
                    method: 'POST',
                    body: formData
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.error || 'Conversion failed');
                }

                // Get the blob and trigger download
                const blob = await res.blob();
                const downloadUrl = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = downloadUrl;
                
                // Try to get filename from header
                const contentDisposition = res.headers.get('Content-Disposition');
                let filename = 'converted_audio.mp3';
                if (contentDisposition) {
                    const match = contentDisposition.match(/filename="?(.+)"?/);
                    if (match) filename = match[1];
                }
                
                a.download = filename;
                document.body.appendChild(a);
                a.click();
                a.remove();
                window.URL.revokeObjectURL(downloadUrl);

                document.getElementById('convertStatus').innerText = 'Conversion successful! Download started.';
                document.getElementById('convertStatus').style.color = '#22c55e';
            } catch (err) {
                document.getElementById('convertStatus').innerText = 'Error: ' + err.message;
                document.getElementById('convertStatus').style.color = '#fbbf24';
            } finally {
                document.getElementById('convertLoader').style.display = 'none';
                document.getElementById('convertBtn').disabled = false;
            }
        }

        // Enter key support for URL
        document.getElementById('urlInput').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') fetchInfo();
        });
    </script>
</body>
</html>
"""


def format_size(bytes_size):
    if not bytes_size:
        return 'Auto'
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_size < 1024.0:
            return f'{bytes_size:.1f} {unit}'
        bytes_size /= 1024.0
    return f'{bytes_size:.1f} TB'


def format_duration(seconds):
    if not seconds:
        return 'Live / Short'
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f'{hours}h {mins}m {secs}s'
    return f'{mins}m {secs}s'


def estimate_sizes(info):
    formats = info.get('formats', [])
    audio_formats = [
        f for f in formats
        if f.get('acodec') != 'none' and f.get('vcodec') == 'none'
    ]
    best_audio = max(
        audio_formats,
        key=lambda x: x.get('abr') or x.get('tbr') or 0,
        default=None,
    )
    audio_size = (
        (best_audio.get('filesize') or best_audio.get('filesize_approx') or 0)
        if best_audio else 0
    )

    def get_video_size(max_height=None):
        v_formats = [f for f in formats if f.get('vcodec') != 'none']
        if max_height:
            v_formats = [f for f in v_formats if (f.get('height') or 0) <= max_height]
        if not v_formats:
            return 0
        best_v = max(v_formats, key=lambda x: (x.get('height') or 0, x.get('tbr') or 0))
        v_size = best_v.get('filesize') or best_v.get('filesize_approx') or 0
        return v_size if best_v.get('acodec') != 'none' else v_size + audio_size

    return {
        'best': format_size(get_video_size(None)),
        '1080p': format_size(get_video_size(1080)),
        '720p': format_size(get_video_size(720)),
        'audio': format_size(audio_size),
    }


@app.route('/health')
def health():
    return jsonify({'status': 'ok'})


@app.route('/')
def index():
    return render_template_string(HTML_PAGE)


@app.route('/info', methods=['POST'])
def get_info():
    data = request.get_json(silent=True) or {}
    url = data.get('url', '').strip()

    if not url:
        return jsonify({'error': 'No URL provided'}), 400

    try:
        validate_video_url(url)
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,
            'extract_flat': False,
            'http_headers': {
                'User-Agent': USER_AGENT,
                'Accept-Language': 'en-US,en;q=0.9',
            },
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        return jsonify({
            'title': (info.get('title') or 'Untitled Video')[:90],
            'thumbnail': info.get('thumbnail') or '',
            'platform': info.get('extractor_key') or info.get('extractor') or 'Web',
            'duration': format_duration(info.get('duration')),
            'sizes': estimate_sizes(info),
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400


@app.route('/download')
def download_file():
    url = request.args.get('url', '').strip()
    quality = request.args.get('quality', 'best')
    if not url:
        return "Missing URL", 400
    if quality not in ("best", "1080p", "720p", "audio"):
        return "Invalid quality", 400

    try:
        validate_video_url(url)
        work_dir = tempfile.mkdtemp(prefix="arnex_dl_")
        ydl_opts = {
            'outtmpl': os.path.join(work_dir, '%(title).80s.%(ext)s'),
            'paths': {'home': work_dir, 'temp': work_dir},
            'retries': 3,
            'fragment_retries': 3,
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,
            'http_headers': {'User-Agent': USER_AGENT, 'Accept-Language': 'en-US,en;q=0.9'},
        }
        if quality == '1080p':
            ydl_opts['format'] = 'bestvideo[height<=1080]+bestaudio/best[height<=1080]/best'
            ydl_opts['merge_output_format'] = 'mp4'
        elif quality == '720p':
            ydl_opts['format'] = 'bestvideo[height<=720]+bestaudio/best[height<=720]/best'
            ydl_opts['merge_output_format'] = 'mp4'
        elif quality == 'audio':
            ydl_opts['format'] = 'bestaudio/best'
            ydl_opts['postprocessors'] = [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}]
        else:
            ydl_opts['format'] = 'bestvideo+bestaudio/best'
            ydl_opts['merge_output_format'] = 'mp4'

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            if quality == 'audio':
                filename = os.path.splitext(filename)[0] + '.mp3'
            elif not os.path.exists(filename):
                base = os.path.splitext(filename)[0]
                for ext in ('.mp4', '.mkv', '.webm', '.mov'):
                    candidate = base + ext
                    if os.path.exists(candidate):
                        filename = candidate
                        break

        if not os.path.isfile(filename):
            raise FileNotFoundError("Downloaded file was not created.")
        response = send_file(filename, as_attachment=True, download_name=os.path.basename(filename))
        return cleanup_after_response(response, work_dir)
    except Exception as e:
        if 'work_dir' in locals():
            shutil.rmtree(work_dir, ignore_errors=True)
        return f"Download failed: {str(e)}", 500


@app.route('/convert', methods=['POST'])
def convert_video():
    if 'video' not in request.files:
        return jsonify({'error': 'No video file uploaded'}), 400
    video_file = request.files['video']
    if video_file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    work_dir = tempfile.mkdtemp(prefix="arnex_convert_")
    unique_id = str(uuid.uuid4())[:8]
    original_name = os.path.splitext(os.path.basename(video_file.filename))[0]
    safe_name = "".join(c for c in original_name if c.isalnum() or c in (' ', '-', '_')).rstrip()[:40]
    input_path = os.path.join(work_dir, f"{unique_id}_input")
    output_path = os.path.join(work_dir, f"{safe_name or 'audio'}_{unique_id}.mp3")

    try:
        video_file.save(input_path)
        cmd = ['ffmpeg', '-nostdin', '-y', '-i', input_path, '-vn', '-acodec', 'libmp3lame', '-b:a', '192k', '-ar', '44100', output_path]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        if result.returncode != 0 or not os.path.isfile(output_path):
            error_msg = result.stderr.decode('utf-8', errors='ignore')[-300:]
            raise RuntimeError(error_msg or "FFmpeg could not convert this file.")

        os.remove(input_path)
        response = send_file(output_path, as_attachment=True,
                             download_name=f"{safe_name or 'converted'}.mp3",
                             mimetype='audio/mpeg')
        return cleanup_after_response(response, work_dir)
    except subprocess.TimeoutExpired:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({'error': 'Conversion took too long. Please try a smaller file.'}), 500
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        return jsonify({'error': f'Conversion failed: {str(e)}'}), 500


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({'error': 'File too large. Maximum upload size is 250 MB.'}), 413


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)