import cv2
import time
import threading
from flask import Flask, Response, render_template_string, request, jsonify

app = Flask(__name__)


class CameraState:
    def __init__(self):
        self.camera = None
        self.is_streaming = False
        self.resolution = (128, 96)
        self.fps = 10
        self.lock = threading.Lock()

    def start_camera(self):
        with self.lock:
            if self.camera is None:
                self.camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                self.apply_settings()
                self.is_streaming = True
                return True
            return False

    def stop_camera(self):
        with self.lock:
            if self.camera:
                self.camera.release()
                self.camera = None
            self.is_streaming = False

    def apply_settings(self):
        if self.camera and self.camera.isOpened():
            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.resolution[0])
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.resolution[1])
            self.camera.set(cv2.CAP_PROP_FPS, self.fps)
            print(f"设置分辨率: {self.resolution} FPS: {self.fps}")

    def update_params(self, width, height, fps):
        with self.lock:
            self.resolution = (width, height)
            self.fps = fps
            if self.camera:
                self.camera.release()
                self.camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                self.apply_settings()

    def get_frame(self):
        with self.lock:
            if self.camera and self.camera.isOpened() and self.is_streaming:
                success, frame = self.camera.read()
                if success:
                    params = [int(cv2.IMWRITE_JPEG_QUALITY), 80]
                    ret, buffer = cv2.imencode('.jpg', frame, params)
                    return buffer.tobytes()
        return None


state = CameraState()

# ---------------- HTML 界面 (带全屏功能) ----------------
HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Web Camera Monitor</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: 'Segoe UI', sans-serif; text-align: center; background: #f0f2f5; margin: 0; padding: 20px; color: #333;}

        .container { 
            width: 90%; 
            max-width: 1200px; 
            margin: 0 auto; 
            background: #ffffff; 
            padding: 20px; 
            border-radius: 12px; 
            box-shadow: 0 6px 20px rgba(0,0,0,0.08); 
        }

        /* --- 视频区域 --- */
        .video-wrapper {
            position: relative;
            width: 100%;
            background: #000;
            border-radius: 8px;
            overflow: hidden;
            box-shadow: 0 4px 10px rgba(0,0,0,0.2);
            margin-bottom: 20px;
            min-height: 200px;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        /* 全屏时的特殊样式 */
        .video-wrapper:fullscreen {
            border-radius: 0;
            width: 100vw;
            height: 100vh;
            display: flex;
            justify-content: center; /* 水平居中 */
            align-items: center;     /* 垂直居中 */
            background: #000;
        }

        /* 兼容 Webkit (Safari/Chrome) */
        .video-wrapper:-webkit-full-screen {
            width: 100%;
            height: 100%;
        }

        img#videoStream { 
            max-width: 100%; 
            max-height: 100vh; /* 限制高度不超过视口 */
            display: block; 
            image-rendering: pixelated; 
        }

        /* --- 悬浮控制条 --- */
        .video-overlay {
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            background: rgba(0, 0, 0, 0.6);
            padding: 10px 15px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            opacity: 0;
            transition: opacity 0.3s ease;
            backdrop-filter: blur(4px);
            z-index: 2147483647; /* 确保全屏时在最上层 */
        }

        .video-wrapper:hover .video-overlay { opacity: 1; }

        .overlay-left { display: flex; gap: 15px; align-items: center; }
        .overlay-right { display: flex; align-items: center; }

        .overlay-group { display: flex; align-items: center; gap: 8px; }

        .overlay-label { color: #ddd; font-size: 12px; font-weight: 600; }

        select.overlay-select {
            background: rgba(255, 255, 255, 0.2);
            border: 1px solid rgba(255, 255, 255, 0.3);
            border-radius: 4px;
            padding: 4px 8px;
            font-size: 13px;
            color: #fff;
            outline: none;
            cursor: pointer;
        }
        select.overlay-select option { background: #333; color: #fff; }
        select.overlay-select:hover { background: rgba(255, 255, 255, 0.3); }

        /* --- 全屏按钮 --- */
        .btn-fullscreen {
            background: none;
            border: none;
            cursor: pointer;
            padding: 5px;
            display: flex;
            align-items: center;
            justify-content: center;
            border-radius: 4px;
            transition: background 0.2s;
        }
        .btn-fullscreen:hover { background: rgba(255,255,255,0.2); }
        .btn-fullscreen svg { width: 20px; height: 20px; fill: white; }

        /* --- 外部主控开关 --- */
        .main-controls { display: flex; justify-content: center; padding: 10px; }
        button#btn-toggle { 
            width: 200px; padding: 12px; border: none; border-radius: 50px; 
            font-size: 16px; font-weight: bold; cursor: pointer; transition: 0.2s; 
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        }
        button.running { background-color: #dc3545; color: white; } 
        button.stopped { background-color: #28a745; color: white; }

        #status-text { margin-top: 10px; color: #888; font-size: 0.85em; }
        #placeholder { color: #888; font-size: 1.2em; display: none; }
    </style>
</head>
<body>
    <div class="container">
        <div class="video-wrapper" id="videoContainer">
            <img id="videoStream" src="/video_feed" alt="">
            <div id="placeholder">摄像头已关闭</div>

            <div class="video-overlay">
                <div class="overlay-left">
                    <div class="overlay-group">
                        <span class="overlay-label">RES</span>
                        <select id="resolution" class="overlay-select" onchange="updateSettings()">
                            <option value="1920,1080">1080p</option>
                            <option value="1280,720">720p</option>
                            <option value="640,480">480p</option>
                            <option value="320,240">240p</option>
                            <option value="128,96" selected>96p (极速)</option>
                        </select>
                    </div>
                    <div class="overlay-group">
                        <span class="overlay-label">FPS</span>
                        <select id="fps" class="overlay-select" onchange="updateSettings()">
                            <option value="30">30</option>
                            <option value="15">15</option>
                            <option value="10" selected>10</option>
                            <option value="5">5</option>
                        </select>
                    </div>
                </div>

                <div class="overlay-right">
                    <button class="btn-fullscreen" onclick="toggleFullscreen()" title="全屏/退出">
                        <svg viewBox="0 0 24 24">
                            <path d="M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z"/>
                        </svg>
                    </button>
                </div>
            </div>
        </div>

        <div class="main-controls">
            <button id="btn-toggle" onclick="toggleCamera()" class="running">关闭摄像头</button>
        </div>
        <div id="status-text">正在运行...</div>
    </div>

    <script>
        let isRunning = true;

        // 全屏切换逻辑
        function toggleFullscreen() {
            const container = document.getElementById('videoContainer');

            if (!document.fullscreenElement) {
                // 进入全屏
                if (container.requestFullscreen) {
                    container.requestFullscreen();
                } else if (container.webkitRequestFullscreen) { /* Safari */
                    container.webkitRequestFullscreen();
                } else if (container.msRequestFullscreen) { /* IE11 */
                    container.msRequestFullscreen();
                }
            } else {
                // 退出全屏
                if (document.exitFullscreen) {
                    document.exitFullscreen();
                } else if (document.webkitExitFullscreen) { /* Safari */
                    document.webkitExitFullscreen();
                } else if (document.msExitFullscreen) { /* IE11 */
                    document.msExitFullscreen();
                }
            }
        }

        // --- 原有逻辑保持不变 ---
        function toggleCamera() {
            const btn = document.getElementById('btn-toggle');
            const img = document.getElementById('videoStream');
            const placeholder = document.getElementById('placeholder');
            const status = document.getElementById('status-text');

            if (!isRunning) {
                status.innerText = "正在启动...";
                fetch('/start_camera', {method: 'POST'})
                    .then(r => r.json())
                    .then(data => {
                        if(data.success) {
                            isRunning = true;
                            img.src = "/video_feed?t=" + new Date().getTime(); 
                            img.style.display = "block";
                            placeholder.style.display = "none";
                            btn.innerText = "关闭摄像头";
                            btn.className = "running";
                            status.innerText = "正在运行";
                        } else {
                            alert("启动失败");
                        }
                    });
            } else {
                fetch('/stop_camera', {method: 'POST'})
                    .then(r => r.json())
                    .then(data => {
                        isRunning = false;
                        img.style.display = "none";
                        img.src = "";
                        placeholder.style.display = "block";
                        btn.innerText = "开启摄像头";
                        btn.className = "stopped";
                        status.innerText = "已停止";
                    });
            }
        }

        function updateSettings() {
            if (!isRunning) return;
            const resVal = document.getElementById('resolution').value.split(',');
            const fpsVal = document.getElementById('fps').value;
            const status = document.getElementById('status-text');
            status.innerText = "切换中...";
            const img = document.getElementById('videoStream');

            fetch('/update_settings', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    width: parseInt(resVal[0]),
                    height: parseInt(resVal[1]),
                    fps: parseInt(fpsVal)
                })
            }).then(r => r.json()).then(data => {
                status.innerText = "参数已更新";
                setTimeout(() => {
                    img.src = "/video_feed?t=" + new Date().getTime();
                    status.innerText = "正在运行";
                }, 500);
            });
        }
    </script>
</body>
</html>
"""


def generate_frames():
    while True:
        frame_bytes = state.get_frame()
        if frame_bytes:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        else:
            time.sleep(0.5)


@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route('/video_feed')
def video_feed():
    if not state.is_streaming:
        return Response(status=204)
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route('/start_camera', methods=['POST'])
def start_camera_route():
    success = state.start_camera()
    return jsonify({"success": success})


@app.route('/stop_camera', methods=['POST'])
def stop_camera_route():
    state.stop_camera()
    return jsonify({"success": True})


@app.route('/update_settings', methods=['POST'])
def update_settings_route():
    data = request.json
    state.update_params(data['width'], data['height'], data['fps'])
    return jsonify({"success": True})


if __name__ == '__main__':
    print("服务已启动: http://0.0.0.0:5000")
    state.start_camera()
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
