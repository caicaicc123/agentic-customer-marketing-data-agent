import argparse
import os
import socket
import subprocess
import sys
from pathlib import Path


def port_is_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex((host, port)) == 0


def main():
    parser = argparse.ArgumentParser(description="启动本地 llama.cpp OpenAI 兼容服务")
    parser.add_argument(
        "--model",
        default=os.getenv(
            "LOCAL_LLM_MODEL_PATH",
            r"D:\ollama\models\qwen2.5-coder-3b-instruct-q4_k_m.gguf",
        ),
    )
    parser.add_argument("--alias", default=os.getenv("LOCAL_LLM_MODEL", "qwen2.5-coder-3b"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--n-ctx", type=int, default=int(os.getenv("LOCAL_LLM_N_CTX", "8192")))
    parser.add_argument("--n-batch", type=int, default=int(os.getenv("LOCAL_LLM_N_BATCH", "256")))
    parser.add_argument("--n-threads", type=int, default=int(os.getenv("LOCAL_LLM_THREADS", "8")))
    parser.add_argument("--n-threads-batch", type=int, default=8)
    parser.add_argument("--n-gpu-layers", type=int, default=int(os.getenv("LOCAL_LLM_GPU_LAYERS", "0")))
    parser.add_argument("--log-dir", default="logs")
    args = parser.parse_args()

    model_path = Path(args.model)
    if not model_path.is_file():
        raise FileNotFoundError(f"Local model not found: {model_path}")
    if port_is_open(args.host, args.port):
        print(f"Local LLM service is already running at http://{args.host}:{args.port}/v1")
        return

    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    stdout = (log_dir / "local_llm.stdout.log").open("a", encoding="utf-8")
    stderr = (log_dir / "local_llm.stderr.log").open("a", encoding="utf-8")

    command = [
        sys.executable,
        "-m",
        "llama_cpp.server",
        "--model",
        str(model_path),
        "--model_alias",
        args.alias,
        "--n_ctx",
        str(args.n_ctx),
        "--n_batch",
        str(args.n_batch),
        "--n_threads",
        str(args.n_threads),
        "--n_threads_batch",
        str(args.n_threads_batch),
        "--n_gpu_layers",
        str(args.n_gpu_layers),
        "--use_mlock",
        "false",
        "--chat_format",
        "chatml",
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--api_key",
        "local",
    ]

    creation_flags = 0
    if os.name == "nt":
        creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=stderr,
        creationflags=creation_flags,
        close_fds=True,
    )
    (log_dir / "local_llm.pid").write_text(str(process.pid), encoding="utf-8")
    print(
        f"Starting local LLM: pid={process.pid}, model={args.alias}, "
        f"endpoint=http://{args.host}:{args.port}/v1"
    )


if __name__ == "__main__":
    main()
