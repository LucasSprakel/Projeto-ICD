# -*- coding: utf-8 -*-
"""

Disciplina: Introducao a Ciencia de Dados

ESTRATEGIA DE AMOSTRAGEM
------------------------
Amostrar apenas os jogadores do topo do ranking enviesaria os dados. Para obter um
pool diverso, usamos os torneios "arena" do Lichess, que sao abertos e reunem
jogadores de todos os niveis. O processo e:

  1. Buscar torneios arena ja finalizados.
  2. Extrair a lista de participantes (username + rating) desses torneios.
  3. Estratificar esses jogadores por FAIXA DE RATING e sortear uma cota de cada faixa.
  4. Baixar as partidas ranqueadas MAIS RECENTES de cada jogador sorteado.
  5. Deduplicar por id da partida (uma partida entre dois jogadores amostrados
     apareceria duas vezes) e salvar em CSV.

CUIDADO COM RATING PROVISORIO
-----------------------------
As primeiras partidas de uma conta usam rating provisorio, e o Lichess aplica
saltos enormes nesses casos (observamos +303 pontos numa unica partida). Isso nao
representa o sistema em regime normal e distorceria a analise do fator k. Por isso:
  - baixamos as partidas mais RECENTES (sort=dateDesc), nao as mais antigas;
  - registramos as colunas provisorio_brancas / provisorio_pretas para permitir
    filtrar essas partidas na analise.
A ordem cronologica exigida pela analise de "tilt" continua disponivel: basta
ordenar pela coluna data_hora.

USO
---
    python coletar_partidas.py

"""

import csv
import json
import os
import random
import sys
import time

import requests


# Faixas de rating usadas para estratificar a amostra de jogadores.
# (nome_da_faixa, rating_minimo, rating_maximo)
FAIXAS_RATING = [
    ("ate_1200",   0,    1199),
    ("1200_1600",  1200, 1599),
    ("1600_2000",  1600, 1999),
    ("2000_mais",  2000, 4000),
]

JOGADORES_POR_FAIXA = 40      # quantos jogadores sortear em cada faixa
PARTIDAS_POR_JOGADOR = 150    # quantas partidas baixar de cada jogador
PARTICIPANTES_POR_TORNEIO = 300

# Modalidades de interesse: xadrez PADRAO nos quatro ritmos de tabuleiro.
# (Exclui variantes como Chess960, Antichess, Crazyhouse, King of the Hill...)
PERFS_ALVO = ["bullet", "blitz", "rapid", "classical"]
MODALIDADES = ",".join(PERFS_ALVO)

# Quantos torneios de CADA modalidade usar para montar o pool de jogadores.
# Balancear aqui e essencial: a lista de torneios finalizados do Lichess e
# dominada por bullet, e sem cota o pool viraria so de jogadores bulletistas.
TORNEIOS_POR_MODALIDADE = 3

PAUSA_ENTRE_REQUISICOES = 1.5   # segundos (o Lichess pede no maximo 1 req/s por rota)
ESPERA_APOS_429 = 65            # se levar rate-limit, espera um minuto cheio

ARQUIVO_SAIDA = "partidas_lichess.csv"
ARQUIVO_CHECKPOINT = "jogadores_processados.txt"

BASE = "https://lichess.org"
HEADERS = {"User-Agent": "projeto-icd-ufpb/1.0 (trabalho academico)"}

# Colunas do dataset final (mesmo schema definido no README).
COLUNAS = [
    "id_partida", "data_hora", "jogador_brancas", "jogador_pretas",
    "rating_brancas", "rating_pretas", "var_rating_brancas", "var_rating_pretas",
    "provisorio_brancas", "provisorio_pretas",
    "resultado", "num_lances", "modalidade", "controle_tempo",
    "abertura_nome", "abertura_eco", "termino", "ranqueada",
]

# =====================================================================


def requisitar(url, params=None, ndjson=False):
    """Faz uma requisicao GET tratando rate-limit (HTTP 429) com espera."""
    headers = dict(HEADERS)
    if ndjson:
        headers["Accept"] = "application/x-ndjson"

    while True:
        resp = requests.get(url, params=params, headers=headers,
                            stream=ndjson, timeout=60)
        if resp.status_code == 429:
            print(f"    [rate-limit] aguardando {ESPERA_APOS_429}s...")
            time.sleep(ESPERA_APOS_429)
            continue
        resp.raise_for_status()
        return resp


def buscar_torneios():
    """Retorna ids de torneios arena finalizados para montar o pool de jogadores.

    Dois filtros importantes:
      - Apenas variante 'standard'. A lista do Lichess mistura torneios de
        Antichess, Crazyhouse, King of the Hill, Chess960 etc.; quem joga esses
        torneios nao esta jogando xadrez padrao e nao deve entrar no pool.
      - Cota por modalidade. A lista e dominada por bullet; sem cota, o pool
        ficaria enviesado para jogadores de bullet e a analise do ritmo de jogo
        (bloco 3) seria inviavel.
    """
    resp = requisitar(f"{BASE}/api/tournament")
    dados = resp.json()

    por_perf = {p: [] for p in PERFS_ALVO}
    for t in dados.get("finished", []):
        variante = (t.get("variant") or {}).get("key")
        perf = (t.get("perf") or {}).get("key")
        if variante != "standard" or perf not in por_perf:
            continue
        por_perf[perf].append(t["id"])

    selecionados = []
    for perf in PERFS_ALVO:
        escolhidos = por_perf[perf][:TORNEIOS_POR_MODALIDADE]
        selecionados.extend(escolhidos)
        print(f"      {perf:>10}: {len(por_perf[perf])} torneio(s) disponivel(is)"
              f" -> {len(escolhidos)} usado(s)")

    if not selecionados:
        print("      [aviso] nenhum torneio padrao finalizado no momento.")
    return selecionados


def buscar_participantes(torneio_id):
    """Retorna [(username, rating)] dos participantes de um torneio arena."""
    resp = requisitar(f"{BASE}/api/tournament/{torneio_id}/results",
                      params={"nb": PARTICIPANTES_POR_TORNEIO}, ndjson=True)
    jogadores = []
    for linha in resp.iter_lines():
        if not linha:
            continue
        try:
            item = json.loads(linha)
        except json.JSONDecodeError:
            continue
        nome = item.get("username")
        rating = item.get("rating")
        if nome and rating:
            jogadores.append((nome, rating))
    return jogadores


def montar_amostra_estratificada():
    """Monta o pool de jogadores e sorteia uma cota por faixa de rating."""
    print("[1/3] Buscando torneios arena para montar o pool de jogadores...")
    torneios = buscar_torneios()
    print(f"      {len(torneios)} torneios encontrados.")

    pool = {}  # username -> rating (dict ja deduplica jogadores repetidos)
    for i, tid in enumerate(torneios, 1):
        try:
            participantes = buscar_participantes(tid)
        except requests.HTTPError as e:
            print(f"      torneio {tid} falhou ({e}); pulando.")
            continue
        for nome, rating in participantes:
            pool[nome] = rating
        print(f"      [{i}/{len(torneios)}] torneio {tid}: "
              f"+{len(participantes)} jogadores (pool = {len(pool)})")
        time.sleep(PAUSA_ENTRE_REQUISICOES)

    print(f"\n[2/3] Estratificando {len(pool)} jogadores por faixa de rating...")
    amostra = []
    for nome_faixa, minimo, maximo in FAIXAS_RATING:
        candidatos = [n for n, r in pool.items() if minimo <= r <= maximo]
        random.shuffle(candidatos)
        escolhidos = candidatos[:JOGADORES_POR_FAIXA]
        amostra.extend(escolhidos)
        print(f"      {nome_faixa:>10}: {len(candidatos):>4} disponiveis -> "
              f"{len(escolhidos)} sorteados")
        if len(escolhidos) < JOGADORES_POR_FAIXA:
            print(f"      [aviso] faixa {nome_faixa} ficou abaixo da cota. "
                  f"Rode o script de novo mais tarde: outros torneios terao "
                  f"finalizado e o checkpoint acumula a amostra.")

    random.shuffle(amostra)
    return amostra


def extrair_partida(jogo):
    """Converte o JSON de uma partida do Lichess numa linha do nosso schema."""
    # Ignora variantes que nao sejam xadrez padrao.
    if jogo.get("variant") != "standard":
        return None

    jogadores = jogo.get("players", {})
    brancas = jogadores.get("white", {})
    pretas = jogadores.get("black", {})

    # Partidas contra anonimos/bots sem conta nao interessam.
    user_b = (brancas.get("user") or {}).get("name")
    user_p = (pretas.get("user") or {}).get("name")
    if not user_b or not user_p:
        return None

    # winner ausente = empate
    vencedor = jogo.get("winner")
    if vencedor == "white":
        resultado = "brancas"
    elif vencedor == "black":
        resultado = "pretas"
    else:
        resultado = "empate"

    movimentos = jogo.get("moves", "")
    num_lances = len(movimentos.split()) if movimentos else 0

    relogio = jogo.get("clock") or {}
    if relogio:
        controle = f"{relogio.get('initial')}+{relogio.get('increment')}"
    else:
        controle = ""

    abertura = jogo.get("opening") or {}

    # createdAt vem em milissegundos desde a epoca.
    criado_ms = jogo.get("createdAt")
    if criado_ms:
        data_hora = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                  time.gmtime(criado_ms / 1000))
    else:
        data_hora = ""

    return {
        "id_partida": jogo.get("id", ""),
        "data_hora": data_hora,
        "jogador_brancas": user_b,
        "jogador_pretas": user_p,
        "rating_brancas": brancas.get("rating", ""),
        "rating_pretas": pretas.get("rating", ""),
        "var_rating_brancas": brancas.get("ratingDiff", ""),
        "var_rating_pretas": pretas.get("ratingDiff", ""),
        # Rating provisorio = conta nova, ainda sem rating estavel. O Lichess aplica
        # saltos enormes nesses casos (ex.: +303 numa unica partida), o que
        # distorceria a analise do fator k. A flag permite filtrar essas partidas.
        "provisorio_brancas": bool(brancas.get("provisional", False)),
        "provisorio_pretas": bool(pretas.get("provisional", False)),
        "resultado": resultado,
        "num_lances": num_lances,
        "modalidade": jogo.get("speed", ""),
        "controle_tempo": controle,
        "abertura_nome": abertura.get("name", ""),
        "abertura_eco": abertura.get("eco", ""),
        "termino": jogo.get("status", ""),
        "ranqueada": jogo.get("rated", ""),
    }


def baixar_partidas(username):
    """Baixa as partidas ranqueadas de um jogador (ordem cronologica)."""
    params = {
        "max": PARTIDAS_POR_JOGADOR,
        "rated": "true",
        "perfType": MODALIDADES,
        "opening": "true",
        "clocks": "false",
        "evals": "false",
        # Pegamos as partidas MAIS RECENTES (dateDesc), e nao as mais antigas.
        # Motivo: as primeiras partidas de uma conta tem rating provisorio, com
        # variacoes absurdas (+303 numa partida), que nao representam o sistema
        # em regime normal. A ordem cronologica exigida pela analise de "tilt"
        # continua garantida, pois basta ordenar pela coluna data_hora.
        "sort": "dateDesc",
    }
    resp = requisitar(f"{BASE}/api/games/user/{username}",
                      params=params, ndjson=True)

    partidas = []
    for linha in resp.iter_lines():
        if not linha:
            continue
        try:
            jogo = json.loads(linha)
        except json.JSONDecodeError:
            continue
        linha_csv = extrair_partida(jogo)
        if linha_csv:
            partidas.append(linha_csv)
    return partidas


def carregar_checkpoint():
    """Jogadores ja processados (permite retomar a coleta de onde parou)."""
    if not os.path.exists(ARQUIVO_CHECKPOINT):
        return set()
    with open(ARQUIVO_CHECKPOINT, "r", encoding="utf-8") as f:
        return {l.strip() for l in f if l.strip()}


def carregar_ids_existentes():
    """Ids de partidas ja salvas (para deduplicar entre execucoes)."""
    if not os.path.exists(ARQUIVO_SAIDA):
        return set()
    with open(ARQUIVO_SAIDA, "r", encoding="utf-8", newline="") as f:
        return {linha["id_partida"] for linha in csv.DictReader(f)}


def main():
    random.seed(42)  # amostragem reprodutivel

    processados = carregar_checkpoint()
    ids_vistos = carregar_ids_existentes()

    if processados:
        print(f"[retomando] {len(processados)} jogadores ja processados, "
              f"{len(ids_vistos)} partidas ja salvas.\n")

    amostra = montar_amostra_estratificada()
    pendentes = [j for j in amostra if j not in processados]

    print(f"\n[3/3] Baixando partidas de {len(pendentes)} jogadores "
          f"(ate {PARTIDAS_POR_JOGADOR} cada)...\n")

    arquivo_novo = not os.path.exists(ARQUIVO_SAIDA)
    saida = open(ARQUIVO_SAIDA, "a", encoding="utf-8", newline="")
    escritor = csv.DictWriter(saida, fieldnames=COLUNAS)
    if arquivo_novo:
        escritor.writeheader()

    checkpoint = open(ARQUIVO_CHECKPOINT, "a", encoding="utf-8")

    total_novas = 0
    try:
        for i, username in enumerate(pendentes, 1):
            try:
                partidas = baixar_partidas(username)
            except requests.HTTPError as e:
                print(f"  [{i}/{len(pendentes)}] {username}: erro ({e}); pulando.")
                continue

            # Deduplica em dois niveis:
            #  (a) entre jogadores: uma partida entre dois jogadores amostrados
            #      seria baixada duas vezes;
            #  (b) DENTRO do proprio lote: a API as vezes repete uma partida na
            #      fronteira de um bloco de resultados. Por isso o id e marcado
            #      como visto ja durante o laco, e nao depois dele.
            novas = []
            for p in partidas:
                if p["id_partida"] in ids_vistos:
                    continue
                ids_vistos.add(p["id_partida"])
                novas.append(p)
                escritor.writerow(p)
            saida.flush()

            checkpoint.write(username + "\n")
            checkpoint.flush()

            total_novas += len(novas)
            duplicadas = len(partidas) - len(novas)
            print(f"  [{i}/{len(pendentes)}] {username}: "
                  f"{len(novas)} novas (+{duplicadas} dup) | "
                  f"total = {len(ids_vistos)} partidas")

            time.sleep(PAUSA_ENTRE_REQUISICOES)
    except KeyboardInterrupt:
        print("\n[interrompido] progresso salvo. Rode de novo para continuar.")
    finally:
        saida.close()
        checkpoint.close()

    print(f"\n=== Coleta finalizada ===")
    print(f"Partidas novas nesta execucao: {total_novas}")
    print(f"Total de partidas no dataset : {len(ids_vistos)}")
    print(f"Arquivo: {ARQUIVO_SAIDA}")


if __name__ == "__main__":
    sys.exit(main())
