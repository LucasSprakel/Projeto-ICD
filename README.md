# O que decide uma partida de xadrez online?

**Introdução à Ciência de Dados** - Prof. Yuri Malheiros - UFPB
**Aluno:** Lucas Sprakel

Este repositório contém um conjunto de 47.380 partidas de xadrez que montei a partir da
API pública do [Lichess](https://lichess.org), junto com as análises que fiz em cima delas.

---

## Do que se trata

Sempre que perco uma partida de xadrez, fica a dúvida: perdi porque o adversário era
melhor, porque ele jogou de brancas, porque eu estava sem tempo no relógio, ou porque eu
ainda estava irritado com a derrota anterior?

A ideia é medir o peso de cada uma dessas coisas
usando dados reais. E, no caminho, aproveitei para testar algo que
sempre me deu curiosidade: **o sistema de rating do Lichess funciona mesmo como promete?**
Quando ele diz que eu tenho 70% de chance de ganhar, eu ganho 70% das vezes?

Organizei o trabalho em cinco perguntas:

1. Quanto vale a vantagem das brancas em pontos de rating?
2. O sistema de rating é bem calibrado?
3. No bullet, a pessoa ainda está jogando xadrez, ou só correndo contra o relógio?
4. Existe abertura, que vence mais do que o rating explicaria?
5. Existe *tilt*? Ou seja: perder uma partida faz você perder a seguinte?

---

## Sobre o conjunto de dados

O arquivo tem **47.380 partidas de xadrez padrão** jogadas no Lichess, envolvendo
**32.907 jogadores diferentes**. Cada linha é uma partida, e traz o rating dos dois
jogadores no momento em que jogaram, quantos pontos cada um ganhou ou perdeu com o
resultado, quem venceu, qual abertura foi usada, quantos lances a partida durou, em qual
ritmo foi jogada e como terminou (xeque-mate, desistência, tempo esgotado...).

Todas as partidas são ranqueadas, ou seja, valeram pontos de rating. Deixei de fora as
variantes (Chess960, Atomic, Crazyhouse e companhia), porque nelas as regras do jogo são
outras e misturá-las com xadrez padrão não faria sentido. Quanto ao ritmo, a distribuição
ficou assim: blitz 54,4%, bullet 27,8%, rapid 17,2% e classical 0,5%. No geral, as brancas
venceram 49,6% das partidas, as pretas 47,0%, e 3,4% terminaram empatadas.

O motivo de esse conjunto servir para as minhas perguntas é que ele tem, ao mesmo tempo,
o **rating dos dois lados** (de onde sai a diferença de força entre os jogadores) e o
**resultado da partida**. Com essas duas coisas dá para comparar o que aconteceu de
verdade com o que o sistema de rating *previa* que ia acontecer, e essa comparação é a
base de todas as cinco análises. Além disso, a coluna com a variação de rating deixa
espiar o funcionamento interno do sistema, e o fato de eu ter as partidas de cada jogador
em ordem cronológica permite investigar o tilt.

---

## Como eu coletei os dados

Não baixei nada pronto. Escrevi um script que puxa as partidas da API pública do Lichess,
que felizmente é aberta e não exige chave de acesso. O código está em
[`coleta/coletar_partidas.py`](coleta/coletar_partidas.py), comentado.

### O problema que tive que resolver primeiro

A parte difícil não é baixar partida, é decidir **de quem** baixar. Se eu pegasse só os
jogadores do topo do ranking, teria um retrato do xadrez de elite, não do xadrez de
verdade. Precisava de uma amostra que fosse do iniciante de 800 ao cara de 2500.

A saída que encontrei foram os **torneios "arena"** do Lichess. Eles são abertos: qualquer
um entra, de qualquer nível. Usei a lista de participantes desses torneios como um
"catálogo" de jogadores de todos os níveis.

O processo ficou assim:

1. Pego os torneios arena que já terminaram, mantendo só os de xadrez padrão.
2. Extraio a lista de participantes de cada um, formando um conjunto de milhares de
   jogadores com seus respectivos ratings.
3. Separo esses jogadores em quatro faixas de rating (até 1200, 1200–1600, 1600–2000 e
   2000+) e sorteio uma cota igual de cada faixa. É isso que garante que iniciante e
   mestre apareçam na mesma proporção.
4. Baixo as partidas de cada jogador sorteado e removo as duplicatas pelo `id_partida`,
   porque se dois jogadores sorteados jogaram entre si, a mesma partida viria duas vezes.

O script dá uma pausa entre as requisições para respeitar o limite do Lichess (e espera
sozinho se tomar um `HTTP 429`), e guarda um checkpoint do que já foi feito, então dá para
parar no meio e continuar depois. Rodei ele duas vezes, em horários diferentes, como os
torneios arena trocam de hora em hora, cada rodada alcança um grupo novo de jogadores.

### Três coisas que contaminaram a amostra

Essas eu só descobri porque fui olhar os dados brutos antes de sair analisando.

**O rating provisório.** Achei uma partida em que o jogador ganhou **+303 pontos de
rating** de uma vez só, enquanto o adversário perdeu apenas 4. Parecia bug, mas não era:
contas novas têm rating "provisório" e sofrem ajustes gigantes até o sistema descobrir o
nível real da pessoa. Se eu tivesse deixado isso na base, minha análise do fator de ajuste
(o `k`) seria 'errada'. Passei a baixar as partidas **mais recentes** de cada jogador em
vez das mais antigas, e criei uma coluna marcando quando o rating era provisório, para
poder filtrar depois.

**Torneios que não eram de xadrez.** Quando olhei a lista de torneios, vi que boa parte era
de Antichess, Crazyhouse, King of the Hill... Quem joga esses torneios não está jogando
xadrez padrão, e ia contaminar a amostra. Passei a filtrar por variante.

**O viés do bullet.** Na primeira coleta, **79% das partidas eram bullet**. Os torneios que terminam a todo momento são quase todos de
bullet, então eu estava caindo num grupo de jogadores viciados nesse ritmo. Isso ia
inviabilizar justamente a pergunta 3, que é sobre o relógio. Resolvi impondo uma cota de
torneios por modalidade, e o bullet caiu para 27,8%.

### O que eu não consegui resolver

Para ser honesto sobre os limites do que fiz:

- **Quase não tenho partidas de `classical`** (0,5% do total). Arenas de xadrez clássico
  são raras no Lichess, e rodar o script mais vezes não resolve. Acabei tirando essa
  modalidade das análises por ritmo.
- **A ordem cronológica completa só existe para os 317 jogadores que sorteei.** Os outros
  32 mil aparecem só como adversários, com uma ou duas partidas. Por isso a análise de
  tilt se limita a esses 317.
- Os jogadores vêm de torneios, então provavelmente são mais engajados que o jogador
  casual médio.

---

## Dicionário de dados

Arquivo: `partidas_lichess.csv` - 47.380 linhas, 18 colunas. Cada linha é uma partida.

| Coluna | Descrição | Exemplo |
|--------|-----------|---------|
| `id_partida` | Identificador único da partida no Lichess. Foi o que usei para remover duplicatas. | `PoF6AIRF` |
| `data_hora` | Quando a partida começou (UTC, padrão ISO 8601). É o que permite colocar as partidas de um jogador em ordem. | `2026-07-12T19:26:35Z` |
| `jogador_brancas` | Nome de usuário de quem jogou de brancas. | `gamlibit` |
| `jogador_pretas` | Nome de usuário de quem jogou de pretas. | `pseb` |
| `rating_brancas` | Rating das brancas no momento da partida, naquela modalidade. | `1989` |
| `rating_pretas` | Rating das pretas no momento da partida, naquela modalidade. | `2235` |
| `var_rating_brancas` | Quantos pontos as brancas ganharam (+) ou perderam (−) com o resultado. É essa coluna que deixa fazer engenharia reversa do sistema de pontuação. | `9` |
| `var_rating_pretas` | O mesmo, para as pretas. | `-9` |
| `provisorio_brancas` | `True` se o rating das brancas ainda era provisório (conta nova). Essas partidas têm ajustes malucos e precisam ser filtradas. | `False` |
| `provisorio_pretas` | O mesmo, para as pretas. | `False` |
| `resultado` | Quem venceu. Valores possíveis: `brancas`, `pretas`, `empate`. | `brancas` |
| `num_lances` | Número de meios-lances (*plies*): cada jogada de um dos lados conta como 1. | `73` |
| `modalidade` | Ritmo da partida: `bullet` (~1 min), `blitz` (~3–5 min), `rapid` (~10–30 min) ou `classical` (mais longo). | `blitz` |
| `controle_tempo` | Tempo no formato `segundos_iniciais+incremento`. O exemplo quer dizer 3 minutos, com 2 segundos de acréscimo por lance. | `180+2` |
| `abertura_nome` | Nome da abertura, como o Lichess identificou. | `Sicilian Defense: Wing Gambit` |
| `abertura_eco` | Código ECO da abertura (a classificação padrão do xadrez). Preferi usar ele nas análises: são 345 códigos contra 1.385 nomes diferentes, que fragmentariam demais a amostra. | `B20` |
| `termino` | Como a partida acabou: `mate`, `resign` (desistência), `outoftime` (tempo esgotado), `draw`, `stalemate` (afogamento), `timeout`, `noStart`. | `mate` |
| `ranqueada` | `True` se a partida valeu rating. Todas as coletadas são. | `True` |

Nas análises, das 47.380 partidas eu uso 44.948 (94,9%). Descarto as que têm rating
provisório de qualquer um dos lados e as que nem chegaram a começar (`noStart` ou zero
lances).

---

## Organização do repositório

```
.
├── README.md
├── coleta/
    ├── coletar_partidas.py        # o script que baixa as partidas do Lichess
    ├── partidas_lichess.csv       # o conjunto de dados (47.380 partidas)
    └── jogadores_processados.txt  # checkpoint, para retomar a coleta

```

## Como rodar

```bash
pip install requests pandas numpy matplotlib

# baixar os dados (pode rodar várias vezes; ele acumula sem duplicar)
cd coleta
python coletar_partidas.py

```

## Os dados

O `partidas_lichess.csv` também está no Google Drive:

<!-- TODO: colar aqui o link da pasta compartilhada -->
[Pasta no Google Drive](https://drive.google.com/drive/folders/1LX7hqVkShnbvtTE7asGT-M17puFf7V9q?usp=sharing)

---

Dados coletados da [API pública do Lichess](https://lichess.org/api), uma plataforma de
xadrez gratuita e de código aberto.
