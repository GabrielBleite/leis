"""Acesso ao acervo: pelo disco (clone) ou direto pela API do GitHub, sem clone.

No modo GitHub, a leitura é arquivo a arquivo (só o que a rotina precisa: índices, estado e as
normas alteradas) e as gravações se acumulam em memória até publicar(), que faz UM commit pela
Git Data API (blobs -> árvore sobre a árvore atual -> commit -> move o ramo, sem force).
Usa o `gh` autenticado, que existe tanto na máquina quanto na nuvem do Claude Code.
"""
import base64, json, os, subprocess, urllib.parse


class Disco:
    """Clone local (comportamento antigo): lê e grava na pasta; o commit fica com quem chama."""

    def __init__(self, raiz="."):
        self.raiz = raiz

    def ler(self, caminho):
        p = os.path.join(self.raiz, caminho)
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return f.read()

    def gravar(self, caminho, texto):
        p = os.path.join(self.raiz, caminho)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(texto)

    def publicar(self, mensagem):
        return None


class ErroGitHub(RuntimeError):
    pass


class Git:
    """Clone parcial sem checkout do acervo (é o caso da nuvem): lê objetos com `git cat-file` e
    publica montando as árvores sem índice nem working tree (hash-object -> mktree -> commit-tree)
    e enviando com `git push`, sem force. Serve onde o proxy aceita push mas não a API de escrita."""

    def __init__(self, raiz=".", remoto="origin", ramo="main"):
        self.raiz, self.remoto, self.ramo = raiz, remoto, ramo
        self.base = self._topo()
        self.novos = {}

    def _git(self, *args, entrada=None):
        r = subprocess.run(["git", "-C", self.raiz, *args], input=entrada, capture_output=True)
        if r.returncode != 0:
            raise ErroGitHub(f"git {' '.join(args[:2])}: {r.stderr.decode('utf-8', 'replace').strip()[:300]}")
        return r.stdout

    def _topo(self):
        for ramo in dict.fromkeys([self.ramo, "main"]):  # ramo de teste ainda inexistente: parte do main
            ref = f"refs/remotes/{self.remoto}/{ramo}"
            try:
                self._git("fetch", "-q", self.remoto, f"+refs/heads/{ramo}:{ref}")
                return self._git("rev-parse", ref).decode().strip()
            except ErroGitHub:
                if ramo == "main":
                    raise

    def ler(self, caminho):
        if caminho in self.novos:
            return self.novos[caminho]
        try:
            return self._git("cat-file", "blob", f"{self.base}:{caminho}").decode("utf-8")
        except ErroGitHub:
            return None

    def gravar(self, caminho, texto):
        self.novos[caminho] = texto

    def _arvore(self, base, mudancas):
        entradas = {}
        if base:
            for item in self._git("ls-tree", "-z", base).split(b"\0"):
                if item:
                    meta, nome = item.split(b"\t", 1)
                    entradas[nome] = meta
        for nome, v in mudancas.items():
            chave = nome.encode("utf-8")
            if isinstance(v, dict):
                atual = entradas.get(chave, b"").split()
                sub = atual[2].decode() if len(atual) == 3 and atual[1] == b"tree" else None
                entradas[chave] = b"040000 tree " + self._arvore(sub, v).encode()
            else:
                entradas[chave] = b"100644 blob " + v.encode()
        dados = b"".join(meta + b"\t" + nome + b"\0" for nome, meta in entradas.items())
        return self._git("mktree", "-z", "--missing", entrada=dados).decode().strip()

    def publicar(self, mensagem):
        if not self.novos:
            return None
        arvore_mud = {}
        for caminho, texto in self.novos.items():
            blob = self._git("hash-object", "-w", "--stdin", entrada=texto.encode("utf-8")).decode().strip()
            *pastas, nome = caminho.split("/")
            no = arvore_mud
            for p in pastas:
                no = no.setdefault(p, {})
            no[nome] = blob
        for _ in range(3):
            topo = self._topo()
            if topo != self.base:
                mexidos = set(self._git("diff", "--name-only", "-z", self.base, topo).decode("utf-8").split("\0"))
                if mexidos & set(self.novos):
                    raise ErroGitHub(f"o ramo {self.ramo} mudou nos mesmos arquivos durante a execução; "
                                     "rode de novo")
            arvore = self._arvore(self._git("rev-parse", f"{topo}^{{tree}}").decode().strip(), arvore_mud)
            commit = self._git("commit-tree", arvore, "-p", topo, entrada=mensagem.encode("utf-8")).decode().strip()
            try:
                self._git("push", "-q", self.remoto, f"{commit}:refs/heads/{self.ramo}")
                self.base, self.novos = commit, {}
                return commit
            except ErroGitHub as e:
                if "rejected" not in str(e) and "fetch first" not in str(e) and "non-fast-forward" not in str(e):
                    raise
        raise ErroGitHub("não consegui enviar o commit depois de 3 tentativas")


class GitHub:
    def __init__(self, repo, ramo="main", base_ramo="main"):
        self.repo, self.ramo = repo, ramo
        if self._ref(ramo) is None:  # ramo de teste: nasce do principal
            self._api("POST", f"repos/{repo}/git/refs",
                      {"ref": f"refs/heads/{ramo}", "sha": self._ref(base_ramo)})
        self.base = self._ref(ramo)
        self.novos = {}

    def _api(self, metodo, rota, corpo=None, bruto=False):
        cmd = ["gh", "api", "-X", metodo, rota]
        if bruto:
            cmd += ["-H", "Accept: application/vnd.github.raw+json"]
        if corpo is not None:
            cmd += ["--input", "-"]
        r = subprocess.run(cmd, input=json.dumps(corpo).encode() if corpo is not None else None,
                           capture_output=True)
        if r.returncode != 0:
            erro = (r.stderr or r.stdout).decode("utf-8", "replace").strip()
            raise ErroGitHub(f"{metodo} {rota}: {erro[:300]}")
        return r.stdout if bruto else json.loads(r.stdout or b"null")

    def _ref(self, ramo):
        try:
            return self._api("GET", f"repos/{self.repo}/git/ref/heads/{ramo}")["object"]["sha"]
        except ErroGitHub as e:
            if "404" in str(e) or "Not Found" in str(e):
                return None
            raise

    def ler(self, caminho):
        if caminho in self.novos:
            return self.novos[caminho]
        rota = f"repos/{self.repo}/contents/{urllib.parse.quote(caminho)}?ref={self.base}"
        try:
            return self._api("GET", rota, bruto=True).decode("utf-8")
        except ErroGitHub as e:
            if "404" in str(e) or "Not Found" in str(e):
                return None
            raise

    def gravar(self, caminho, texto):
        self.novos[caminho] = texto

    def publicar(self, mensagem):
        """Um commit com tudo o que foi gravado. Devolve o sha, ou None se não havia nada."""
        if not self.novos:
            return None
        r = f"repos/{self.repo}"
        entradas = []
        for caminho, texto in sorted(self.novos.items()):
            blob = self._api("POST", f"{r}/git/blobs",
                             {"content": base64.b64encode(texto.encode("utf-8")).decode(), "encoding": "base64"})
            entradas.append({"path": caminho, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        for _ in range(3):
            topo = self._ref(self.ramo)
            if topo != self.base:  # alguém publicou no meio: só segue se não mexeu nos mesmos arquivos
                cmp = self._api("GET", f"{r}/compare/{self.base}...{topo}")
                mexidos = {f["filename"] for f in cmp.get("files", [])}
                if len(mexidos) >= 300 or mexidos & set(self.novos):
                    raise ErroGitHub(f"o ramo {self.ramo} mudou nos mesmos arquivos durante a execução; "
                                     "rode de novo")
            arvore_base = self._api("GET", f"{r}/git/commits/{topo}")["tree"]["sha"]
            arvore = self._api("POST", f"{r}/git/trees", {"base_tree": arvore_base, "tree": entradas})["sha"]
            commit = self._api("POST", f"{r}/git/commits",
                               {"message": mensagem, "tree": arvore, "parents": [topo]})["sha"]
            try:
                self._api("PATCH", f"{r}/git/refs/heads/{self.ramo}", {"sha": commit, "force": False})
                self.base, self.novos = commit, {}
                return commit
            except ErroGitHub as e:
                if "422" not in str(e) and "fast forward" not in str(e).lower():
                    raise
        raise ErroGitHub("não consegui mover o ramo depois de 3 tentativas")
