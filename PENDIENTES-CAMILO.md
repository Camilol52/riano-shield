# Lo que falta y solo tú puedes hacer (unos 15 minutos)

Yo no escribo contraseñas, códigos ni llaves de API. Todo lo demás está listo.

## 1. Llave gratis del modelo (elige una, o las dos)
- **Groq** (más rápido): https://console.groq.com/keys → "Create API Key". Ojo: el 20-12-2026 el registro con
  GitHub y con Google me dio error de su lado ("We couldn't complete your sign-up"). Prueba de nuevo o con correo.
- **Gemini** (Google, plan gratis): https://aistudio.google.com/apikey → "Create API key".

Pégala en `C:\Users\camig\Desktop\riano-shield\.env` (copia `.env.example` y renómbralo a `.env`):
```
GROQ_API_KEY=gsk_...
GEMINI_API_KEY=...
```
Sin llave, la app usa el modelo local (Ollama, qwen3:8b) y funciona igual, pero solo en tu PC.

## 2. Langfuse (trazas) — la cuenta YA existe
Entré con tu Google y quedó la organización con el proyecto "My Project" (región EU, plan Hobby gratis).
https://cloud.langfuse.com → Settings → API Keys → Create → copia las dos llaves al `.env`:
```
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

## 3. Publicar el backend en Hugging Face Spaces (gratis)
1. Crea la cuenta en https://huggingface.co/join (pide contraseña, por eso no la creé yo).
2. New Space → nombre `riano-shield` → SDK **Docker** → Blank → Public.
3. En el Space: Settings → Variables and secrets → agrega `GROQ_API_KEY` (y/o `GEMINI_API_KEY`, las de
   Langfuse) y la variable `ALLOWED_ORIGINS` = la dirección de Vercel del paso 4.
4. Settings (de tu perfil) → Access Tokens → token con permiso *write*.
5. En GitHub, repo `riano-shield` → Settings → Secrets → Actions: `HF_TOKEN` (el token) y `HF_SPACE`
   (`tu-usuario/riano-shield`). Desde ahí, cada push a `main` despliega solo (`.github/workflows/ci.yml`).

## 4. Publicar la web en Vercel (ya tienes cuenta)
Add New → Project → importa `riano-shield` → Root Directory: `web` → variable
`NEXT_PUBLIC_API_URL` = `https://tu-usuario-riano-shield.hf.space` → Deploy.

## 5. Subir el repo a GitHub
```powershell
cd C:\Users\camig\Desktop\riano-shield
git remote add origin https://github.com/Camilol52/riano-shield.git
git push -u origin main
```
(Crea antes el repo vacío en GitHub con ese nombre.)
