// camera.js (completo) - selección de cámara local <-> cámara IP (URL) + test + persistencia
const video = document.getElementById('video');
const ipimg = document.getElementById('ipcam'); // <img id="ipcam"> en camera.html
let stream = null;
let sending = false;

// ID de curso desde el input hidden en camera.html
const courseIdInput = document.getElementById('course-id');
const courseId = courseIdInput ? Number(courseIdInput.value) : null;

// Hacemos sessionId global (para que el backend lo vincule)
window.sessionId = null;

// Elementos adicionales (pueden no existir si no añadiste los inputs en el HTML)
const ipUrlInput = document.getElementById('ip-url-input'); // input para URL de la cámara IP
const testIpBtn = document.getElementById('test-ip');       // botón "Probar"
const startIpBtn = document.getElementById('start-ip');     // botón "Iniciar IP Cam"

// ---------- Utilidades de log ----------
function logAppend(msg) {
  const log = document.getElementById('log');
  if (!log) return;
  log.textContent += `\n${msg}`;
  log.scrollTop = log.scrollHeight;
}

// ---------- Sesión (auto) ----------
async function ensureSessionStarted() {
  if (!courseId) {
    console.warn("⚠️ No hay courseId.");
    logAppend("⚠️ No hay curso seleccionado.");
    return;
  }
  if (window.sessionId) return; // ya hay sesión

  try {
    const formData = new FormData();
    formData.append('course_id', courseId);

    const res = await fetch('/api/start-session/', {
      method: 'POST',
      body: formData,
      credentials: 'same-origin'
    });

    const text = await res.text();
    console.log('[start-session] status:', res.status, 'body:', text);
    let data;
    try { data = JSON.parse(text); } catch { data = null; }

    if (res.ok && data && data.status === 'ok') {
      window.sessionId = data.session_id;
      logAppend(`✅ Sesión iniciada (${data.date}) [auto]`);
    } else {
      logAppend('⚠️ No se pudo iniciar sesión (auto). Revisa consola.');
    }
  } catch (e) {
    console.error(e);
    logAppend('⚠️ Error iniciando sesión (auto).');
  }
}

async function ensureSessionStopped() {
  if (!window.sessionId) return; // no hay sesión que cerrar
  try {
    const formData = new FormData();
    formData.append('session_id', window.sessionId);

    const res = await fetch('/api/stop-session/', {
      method: 'POST',
      body: formData,
      credentials: 'same-origin'
    });

    const text = await res.text();
    console.log('[stop-session] status:', res.status, 'body:', text);
    let data;
    try { data = JSON.parse(text); } catch { data = null; }

    if (res.ok && data && data.status === 'ok') {
      logAppend('🛑 Sesión finalizada y guardada (auto).');
    } else {
      logAppend('⚠️ No se pudo finalizar la sesión (auto). Revisa consola.');
    }
  } catch (e) {
    console.error(e);
    logAppend('⚠️ Error finalizando sesión (auto).');
  } finally {
    window.sessionId = null;
  }
}

// ---------- Utilities: camera devices ----------
async function enumerateCameras() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return [];
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.filter(d => d.kind === 'videoinput');
  } catch (e) {
    console.warn('enumerateDevices failed', e);
    return [];
  }
}

function stopCurrentStream() {
  if (stream) {
    try {
      stream.getTracks().forEach(t => t.stop());
    } catch (e) { /* ignore */ }
    stream = null;
  }
}

// Crea o actualiza un <select id="cameraSelect"> con las cámaras
async function populateCameraSelect() {
  let sel = document.getElementById('cameraSelect');

  // Si no existe, crea uno y lo inserta antes del botón start
  if (!sel) {
    const startBtn = document.getElementById('start');
    if (!startBtn) return;
    sel = document.createElement('select');
    sel.id = 'cameraSelect';
    sel.className = 'border rounded px-2 py-1 mr-2 text-sm';
    const wrapper = document.createElement('span');
    wrapper.className = 'camera-select-wrapper';
    wrapper.appendChild(sel);
    startBtn.parentNode.insertBefore(wrapper, startBtn);
  }

  // Limpiar opciones actuales
  sel.innerHTML = '';

  // Obtener cámaras
  let cams = await enumerateCameras();

  // Si labels están vacíos (sin permiso), no mostrar nombres hasta pedir permiso.
  const needPermission = cams.every(c => !c.label);

  if (needPermission) {
    // Añadimos opción genérica para que el usuario haga click en "Start" y se pida permiso
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'Seleccionar cámara (permiso requerido)';
    sel.appendChild(option);
    return sel;
  }

  // Llenar con deviceId y label
  cams.forEach(c => {
    const opt = document.createElement('option');
    opt.value = c.deviceId;
    opt.textContent = c.label || `Cámara (${c.deviceId})`;
    sel.appendChild(opt);
  });

  return sel;
}

// Intenta pedir permiso discretamente para obtener labels (no se usa automáticamente salvo cuando se necesita)
async function ensurePermissionAndPopulate() {
  // Si ya hay cámaras con labels, solo populate
  let cams = await enumerateCameras();
  if (cams.some(c => c.label)) {
    return populateCameraSelect();
  }

  // Pedir permiso mínimo
  try {
    const tmpStream = await navigator.mediaDevices.getUserMedia({ video: true });
    // cerramos inmediatamente
    tmpStream.getTracks().forEach(t => t.stop());
  } catch (e) {
    // usuario negó o no hay camara; no forzamos más
    console.warn('Permiso cámara no concedido o no disponible', e);
  }

  // Re-enumerar y poblar
  return populateCameraSelect();
}

// ---------- Helper: start stream with optional deviceId ----------
async function startStreamWithDevice(deviceId) {
  // detener si ya hay uno
  stopCurrentStream();

  const constraints = deviceId ? { video: { deviceId: { exact: deviceId } } } : { video: true };

  try {
    stream = await navigator.mediaDevices.getUserMedia(constraints);
    video.srcObject = stream;
    // si device labels estaban vacíos, re-populate select now that permission granted
    populateCameraSelect().catch(() => {});
    return true;
  } catch (err) {
    console.error('Error al abrir cámara con deviceId:', deviceId, err);
    return false;
  }
}

// ---------- Webcam ----------
const startBtn = document.getElementById('start');
if (startBtn) {
  startBtn.addEventListener('click', async () => {
    try {
      // Auto: crea sesión si no existe
      await ensureSessionStarted();

      // Mostrar video, ocultar ipcam
      if (ipimg) { ipimg.removeAttribute('src'); ipimg.style.display = 'none'; }
      if (video) { video.style.display = 'block'; }

      // Si el select existe pero está vacío y necesitamos permiso -> pedir permiso y repoblar
      const sel = document.getElementById('cameraSelect');
      if (sel && sel.options.length === 1 && sel.options[0].value === '') {
        // intentar pedir permiso para mostrar nombres
        await ensurePermissionAndPopulate();
      }

      // Si existe select y tiene una cámara seleccionada, usamos su deviceId
      let deviceId = null;
      const selectEl = document.getElementById('cameraSelect');
      if (selectEl && selectEl.value) {
        deviceId = selectEl.value;
      }

      // Intentar abrir la cámara seleccionada; si falla, caer al dispositivo por defecto
      const opened = await startStreamWithDevice(deviceId);
      if (!opened && deviceId) {
        logAppend('⚠️ No se pudo abrir la cámara seleccionada, intentando cámara por defecto.');
        await startStreamWithDevice(null);
      }

      sending = true;
      sendFrames();
    } catch (error) {
      console.error("Error al acceder a la cámara:", error);
      logAppend('⚠️ Error al acceder a la cámara.');
    }
  });
}

// ---------- IP Cam: Test + Start (usa url del input si se proporciona) ----------
if (testIpBtn) {
  testIpBtn.addEventListener('click', async () => {
    const url = (ipUrlInput && ipUrlInput.value) ? ipUrlInput.value.trim() : '';
    if (!url) { alert('Ingresa la URL de la cámara'); return; }
    try {
      const res = await fetch('/api/ipcam-test/', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        credentials: 'same-origin',
        body: JSON.stringify({ url })
      });
      const data = await res.json();
      if (res.ok && data.status === 'ok') {
        alert('Conexión OK (status 200)');
      } else {
        alert('Fallo al conectar (HTTP ' + (data.code || '??') + ')');
      }
    } catch (e) {
      console.error(e);
      alert('Error de red al probar cámara');
    }
  });
}

if (startIpBtn) {
  startIpBtn.addEventListener('click', async () => {
    try {
      // Auto: crea sesión si no existe
      await ensureSessionStarted();

      // Apaga webcam si estaba
      if (stream) stopCurrentStream();
      if (video) { video.pause?.(); video.srcObject = null; video.style.display = 'none'; }

      // Prefer URL del input (guardada en localStorage) o fallback
      const savedUrl = localStorage.getItem('preferred_ip_url') || '';
      const inputUrl = (ipUrlInput && ipUrlInput.value) ? ipUrlInput.value.trim() : '';
      const urlToUse = inputUrl || savedUrl || null;

      const streamSrc = urlToUse ? `/ipcam/stream/?url=${encodeURIComponent(urlToUse)}` : '/ipcam/stream/';

      if (ipimg) {
        ipimg.src = streamSrc;
        ipimg.style.display = 'block';
      }

      // Espera a que cargue algo (no bloqueante largo)
      await new Promise(res => {
        if (!ipimg) return res();
        if (ipimg.complete) return res();
        ipimg.onload = () => res();
        setTimeout(res, 400);
      });

      // guardar preferencia si se pasó url
      if (urlToUse) {
        localStorage.setItem('preferred_ip_url', urlToUse);
      }

      sending = true;
      sendFrames();
    } catch (e) {
      console.error('Error iniciando IP cam:', e);
      logAppend('⚠️ Error iniciando IP cam.');
    }
  });
}

// ---------- STOP (ambos) ----------
const stopBtn = document.getElementById('stop');
if (stopBtn) {
  stopBtn.addEventListener('click', async () => {
    // detiene envío de frames y streams
    sending = false;
    if (stream) stopCurrentStream();

    // Limpia IP cam
    if (ipimg) { ipimg.removeAttribute('src'); ipimg.style.display = 'none'; }

    // Restablece video vacío
    if (video) { video.style.display = 'block'; video.removeAttribute('src'); video.load(); }

    // Auto: cierra sesión si estaba abierta
    await ensureSessionStopped();
  });
}

// ---------- Selección de origen ----------
function getFrameSource() {
  if (ipimg && ipimg.style.display !== 'none' && ipimg.src) return ipimg;
  return video;
}

// ---------- Envío de frames ----------
function sendFrames() {
  if (!sending) return;

  const src = getFrameSource();
  if (!src) return;

  const w = (src.videoWidth || src.naturalWidth || 640);
  const h = (src.videoHeight || src.naturalHeight || 480);

  if (!w || !h) {
    setTimeout(sendFrames, 300);
    return;
  }

  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(src, 0, 0, w, h);

  const dataUrl = canvas.toDataURL('image/jpeg', 0.7);

  fetch('/api/recognize/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({
      image: dataUrl,
      course_id: courseId,
      session_id: window.sessionId || null
    })
  })
  .then(response => response.json())
  .then(async data => {
    const log = document.getElementById('log');
    if (log) log.innerText = JSON.stringify(data, null, 2);

    if (data && data.student_id && data.name !== "Desconocido") {
      if (log) log.innerText += `\nReconocido: ${data.name} (${data.student_id})`;

      if (!courseId) {
        console.warn("⚠️ No hay curso seleccionado, no se puede registrar asistencia.");
        setTimeout(sendFrames, 1500);
        return;
      }

      try {
        // Enviar course_id y (si existe) sessionId para que el backend lo ligue a la sesión
        const payload = { student_id: data.student_id, course_id: courseId };
        if (typeof window.sessionId === 'number' || typeof window.sessionId === 'string') {
          payload.session_id = window.sessionId;
        }

        const markResponse = await fetch('/api/mark/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
          credentials: 'same-origin'
        });

        const markText = await markResponse.text();
        console.log('[mark] status:', markResponse.status, 'body:', markText);
        let markResult;
        try { markResult = JSON.parse(markText); } catch { markResult = null; }

        if (log) {
          if (markResponse.ok && markResult && markResult.status === 'ok') {
            log.innerText += `\n✅ Asistencia marcada para ${data.name}`;
          } else {
            log.innerText += `\n⚠️ Error al marcar asistencia (ver consola)`;
          }
        }
      } catch (err) {
        console.error("Error al marcar asistencia:", err);
        logAppend('⚠️ Error al marcar asistencia.');
      }
    }
  })
  .catch(err => {
    console.error("Error en el envío de frame:", err);
    logAppend('⚠️ Error enviando frame.');
  })
  .finally(() => {
    setTimeout(sendFrames, 1500);
  });
}

// populate camera select at load (best-effort) + restore ip url from localStorage
window.addEventListener('load', () => {
  populateCameraSelect().catch(() => {});
  // restore saved ip url
  try {
    const savedUrl = localStorage.getItem('preferred_ip_url');
    if (savedUrl && ipUrlInput) ipUrlInput.value = savedUrl;
    // save when user changes input
    if (ipUrlInput) {
      ipUrlInput.addEventListener('change', () => {
        localStorage.setItem('preferred_ip_url', ipUrlInput.value.trim());
      });
    }
  } catch (e) { /* ignore storage issues */ }
});
