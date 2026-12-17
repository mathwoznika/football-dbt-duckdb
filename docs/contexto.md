# Contexto e decisões

Por que o projeto é do jeito que é. O operacional está no `CLAUDE.md` na raiz;
aqui fica o raciocínio, para quem (ou o que) precisar mexer sem repetir erros já
cometidos.

## O que restringe tudo: a cota

Plano Free da API-Football: **100 requisições por dia**, 10 por minuto, e apenas
as temporadas **2022 a 2024**. Pedir 2025 devolve erro de plano.

Esse é o fato que molda o resto. O recurso escasso é a requisição, não o disco —
o raw completo projetado dá cerca de 10 MB. Daí a regra de gravar a resposta
íntegra e nunca reprocessar contra a API: se um campo for descartado na
extração, recuperá-lo custa cota e dias de espera.

O plano pago (7.500/dia) libera de 2015 em diante, que é quando a API passa a ter
estatística completa. Com ele, o futebol brasileiro inteiro de 2015 a hoje sai em
cerca de uma semana de extração.

## As ondas da extração

A extração se monta em ondas porque um dado depende do outro, e o custo entre
elas difere em ordens de grandeza.

| onda | o que busca | custo |
|---|---|---|
| 1 | calendário do Coritiba, técnicos, transferências | 5 requisições |
| 2 | ligas, times, classificações, calendário das ligas inteiras, artilheiros | ~40 |
| 3 | estatística, eventos, escalação e notas — **por jogo** | 4 × 168 = 672 |

A onda 1 é semente: dela sai a lista de ligas-temporada que o Coritiba disputou,
e é essa lista que monta a onda 2. Sem ela não haveria como saber quais
competições buscar.

**Profundidade só para o Coritiba, largura para todo mundo.** A onda 3 custa 4
requisições por jogo; fazê-la para os 1.746 jogos das ligas seria ~7.000
requisições. Mas o placar de todos eles custou 9 (`fixtures` por liga-temporada).
É isso que dá contexto de adversário — para prever Coritiba × Santos você precisa
da forma do Santos contra todo mundo, não só contra o Coritiba.

## O escopo é declarativo porque ele vai mudar

O objetivo final não é o Coritiba: é o futebol brasileiro inteiro, incluindo
Libertadores e Sul-Americana. O recorte num clube é uma **consequência da cota**,
não do interesse — 100 requisições por dia não comportam outra coisa.

Por isso `extrair.py` separa o *escopo* do *mecanismo*. O bloco `ESCOPO` tem dois
modos:

| modo | semente | quando |
|---|---|---|
| `time` | o calendário de um clube | hoje, no Free |
| `ligas` | uma lista explícita de competições | no plano pago |

E `profundidade` controla o alcance da onda 3, que é a parte cara: `semente` só
os jogos do clube (~670 chamadas), `tudo` todos os jogos de todas as ligas do
escopo (~7.000 para os 9 pares atuais).

O resto do arquivo não muda entre os dois modos, porque as ondas 2 e 3 já
trabalham sobre o conjunto de pares (liga, temporada) — independentemente de
como esse conjunto apareceu. Virar a chave é editar três linhas, não reescrever
o extrator.

### O escopo do plano pago, decidido e medido

Três decisões tomadas em 17/08/2026, registradas porque o resto do desenho
depende delas:

| decisão | escolha |
|---|---|
| competições | Série A, Série B, Copa do Brasil, Libertadores, Sul-Americana e os **8 estaduais principais** |
| temporadas | 2015 a 2026, incluindo a corrente |
| datasets cumulativos | **gravar só quando mudou, versionado** — nunca sobrescrever |

Os 8 estaduais são a divisão 1, nunca A2, U20 ou Recopa, que são competições
diferentes com id próprio. Os ids saíram de uma requisição a
`/leagues?country=Brazil`, que devolve **109 ligas brasileiras** de uma vez:

```
 475 Paulista A1    624 Carioca 1     629 Mineiro 1      477 Gaucho 1
 606 Paranaense 1   602 Baiano 1      622 Pernambucano 1 604 Catarinense 1
  71 Serie A         72 Serie B        73 Copa do Brasil
  13 Libertadores    11 Sul-Americana
```

**A janela de temporadas não é a mesma para todas, e supor que era inflou a
estimativa em 46%.** O que a API realmente tem:

| liga | temporadas | pares |
|---|---|---|
| Série A, Série B | 2015-2026 | 12 cada |
| Copa do Brasil | 2016-2026 | 11 |
| Libertadores, Sul-Americana | 2019-2026 | 8 cada |
| os 8 estaduais | 2020-2026 | 7 cada |

São **107 pares (liga, temporada)**, não 156. Estadual antes de 2020 não existe
na fonte, e a Libertadores começa em 2019 — pedir 2015 ali gastaria cota para
receber vazio.

### A cobertura é declarada, não precisa ser descoberta

O `SEM_DADO` foi montado gastando cota e lendo arquivos vazios — 43 requisições
jogadas fora, como registra *Vazio não é o mesmo que faltando*. **A API declarava
isso desde sempre**, no bloco `coverage` de cada temporada do `/leagues`, que já
gravamos e que o `bronze_leagues` já expõe em `cobre_eventos`,
`cobre_escalacao`, `cobre_stats_jogo`, `cobre_stats_jogador` e
`cobre_classificacao`.

A conferência contra o que medimos à mão fecha exatamente:

```
Paranaense 606    cobre_stats_jogo=false  cobre_stats_jogador=false
Copa do Brasil    cobre_classificacao=false
Serie A / B       tudo true
```

São os dois pares do `SEM_DADO` e o "copa não tem tabela". Então a lista
hardcoded pode sair de cena e a fila passa a consultar a flag — que é **por liga
e temporada**, granularidade melhor que a do `SEM_DADO`, e que funciona para
competição que nunca vimos.

**Como ler a flag, e isto importa:** `false` significa "não existe" e é seguro
pular. `true` **não** promete completude — a Copa do Brasil tem
`cobre_stats_jogo = true` e ainda assim 3 de 8 jogos vieram sem estatística. A
flag elimina o desperdício certo, não a cobertura parcial.

**O que ela revelou sobre os estaduais.** A conclusão registrada como "o
Paranaense é raso na API" não é sobre o Paranaense: Mineiro, Gaúcho, Baiano,
Catarinense e Paranaense declaram **só evento e escalação** em todas as sete
temporadas. O Paulista A1 é a exceção, com cobertura completa desde 2020, e o
Carioca virou completo em 2025. Série B 2015-2016 também não tem estatística, e
a Copa do Brasil de 2016 não tem dado de jogador.

Custo do backfill da onda 3 no escopo decidido, com a estimativa de jogos por
temporada que só a onda 2 confirma:

```
pedindo os 4 datasets sempre :  70.328 requisicoes  ~9 dias a 7.500/dia
respeitando a flag           :  60.946              ~8 dias
economia por ler o que ja temos:  9.382  (13%)
```

Treze por cento é menos do que parece valer o esforço, e vale por outro motivo:
a economia é **automática e vale para competição futura**. Toda vez que o escopo
crescer, a flag já sabe a resposta que o `SEM_DADO` só saberia depois de gastar.

**O ritmo também é do plano, e isso não é detalhe.** O intervalo entre chamadas
era fixo em 6,5s, dimensionado para as 10 por minuto do Free. No plano pago,
7.000 chamadas nesse ritmo levariam **12,8 horas**; a 300 por minuto, 26
minutos. O `definir_ritmo()` deriva o intervalo do limite do plano.

## Vazio não é o mesmo que faltando

Requisição que volta sem nada custa igual a uma que traz dado, e o arquivo vazio
gravado impede tentar de novo — o que é proposital, mas só quando o vazio é
definitivo.

O `SEM_DADO` lista os pares (dataset, liga) que a fonte não cobre. Ele foi
montado com evidência, não com suposição: `python extrair.py --diagnostico` lê
`data/raw` e mostra onde tudo que já foi extraído voltou vazio. O Paranaense
apareceu com 24 arquivos de estatística e 23 de jogadores, todos sem uma linha,
enquanto evento e escalação vieram normalmente nos mesmos jogos.

Ganho: a fila caiu de 243 para 200 pendências — 43 requisições que iam voltar
vazias, 18% do que restava.

**Mas vazio nem sempre é desperdício.** Copa não tem tabela de classificação,
então `standings` vazio na Copa do Brasil é a resposta certa, e custou 1
requisição por liga-temporada em vez de 1 por jogo. Por isso o diagnóstico só
sugere `SEM_DADO` para os quatro datasets por jogo, que são onde o desperdício
se acumula. A leitura continua sendo humana; a ferramenta só mostra o número.

**Atualização de 17/08/2026: havia um caminho mais barato, e ele estava no
payload.** Todo esse trabalho de medir vazio pode ser substituído pela flag de
cobertura que a própria API declara em `/leagues` — ver *A cobertura é declarada,
não precisa ser descoberta*. As 43 requisições não precisavam ter sido gastas.

O `--diagnostico` continua útil, mas o papel dele muda: em vez de **descobrir** o
que a fonte não cobre, ele passa a **conferir a flag contra a realidade**, que é
onde o valor real está — a Copa do Brasil declara `cobre_stats_jogo = true` e
entrega 3 de 8 jogos vazios, e só a leitura dos arquivos revela isso.

## Extraído não é o mesmo que definitivo

O `ja_extraido` é uma linha só — `arquivo.exists() and st_size > 0` — e ela
carrega uma suposição que nunca foi examinada: **que a resposta da API para uma
mesma pergunta não muda com o tempo.** Para a maior parte do escopo isso é
verdade. Para uma parte não é, e enquanto a extração era uma fila de mão única
com destino a zero, a diferença não aparecia.

Ela aparece agora, por dois motivos que chegaram juntos: a fila zerou (então
"rodar de novo" deixou de significar "continuar" e passou a significar
"reconferir"), e o plano pago vai abrir uma temporada **em andamento** — o
`leagues/71` já lista 2026 como `current`, de 28/01 a 02/12/2026.

### O que fecha o registro

A pergunta útil não é "esse dataset muda?", é **"o que precisa acontecer no mundo
para essa resposta parar de mudar?"**. A chave de `params` responde quase sozinha:

| dataset | chave | o que fecha | re-extrair |
|---|---|---|---|
| `transfers` | `team` | nada | toda execução |
| `coachs` | `team` | nada — e **reescreve** o passado | toda execução |
| `leagues` | `id` | o ano vira | anual |
| `standings` | `league,season` | fim da temporada | enquanto ela corre |
| `topscorers` | `league,season` | fim da temporada | enquanto ela corre |
| `fixtures` | `team,season` | fim da temporada | enquanto ela corre |
| `fixtures_liga` | `league,season` | fim da temporada | enquanto ela corre |
| `teams` | `league,season` | início da temporada | uma vez, após o início |
| `fixture_statistics` | `fixture` | o apito final | nunca |
| `fixture_events` | `fixture` | o apito final | nunca |
| `fixture_lineups` | `fixture` | o apito final | nunca |
| `fixture_players` | `fixture` | o apito final | nunca |

Três grupos, e o do meio é o que não existia no projeto até agora: dado com
**validade que expira sozinha**. Uma classificação de 2022 é eterna; a de 2026 é
perecível até dezembro.

### Medido, não deduzido

A tabela acima não é raciocínio de arquiteto — as quatro linhas que importavam
foram conferidas contra a API ao vivo, 4 requisições, diff canônico do bloco
`response` contra o arquivo em disco:

```
coachs          team=147                   *** MUDOU ***
transfers       team=147                   *** MUDOU ***   (+1 linha)
leagues         id=71                      identico
fixture_events  fixture=814566 (2022)      identico
standings       league=71 season=2022      identico
```

Amostra pequena e vale dizer o tamanho: **1 partida de 168** e **1 temporada
encerrada de 10**. O que essas duas provam é que a imutabilidade *pós-apito* e
*pós-temporada* não é wishful thinking; não provam ausência de exceção. Os dois
positivos, ao contrário, bastam sozinhos: um dataset que mudou, mudou.

O `leagues` sair idêntico é o resultado menos informativo dos cinco, e por um
motivo bobo — as duas extrações foram no mesmo mês. O que muda ali é o array
`seasons` ganhar entrada e a flag `current` andar, e isso acontece uma vez por
ano. A medição confirma "estável dentro do ano", não "estável".

### O risco que não foi medido

Entre o apito final e o dado completo pode haver uma janela. A API pode publicar
nota de jogador, ou preencher estatística, minutos ou horas depois do `FT` — e o
`extrair.py` já pede os quatro endpoints assim que o status entra em `ENCERRADO`.
Hoje isso é inofensivo porque nossos jogos mais recentes são de 2024 e foram
extraídos em 2026, dois anos de folga. Passa a importar no dia em que a extração
acompanhar temporada corrente.

Não temos evidência nem a favor nem contra, e o jeito de conseguir é direto:
extrair um jogo recém-encerrado, extrair de novo 24h depois, comparar. Enquanto
isso não for medido, a suposição segura é que **existe** janela de acomodação, e
um jogo só deve ser considerado fechado algum tempo após o `FT`.

### Duas armadilhas do plano pago que isto revelou

Mapear a mutabilidade fez aparecer dois problemas que não são sobre mutabilidade,
e que quebrariam a virada de plano:

**O modo `ligas` não gera `coachs` nem `transfers`.** Os dois nascem dentro do
`if ESCOPO["modo"] == "time"`, porque sem clube semente não há de quem buscar. A
decisão está comentada no código e o motivo é de custo — mas a consequência não
estava escrita em lugar nenhum: virar a chave para `"ligas"` **apaga a página de
transferências do front**, que é alimentada só por esse dataset. O conserto é uma
onda por time (2 requisições × 153 times = 306, ou 4% de um dia pago), não a
remoção do recorte.

**As temporadas do plano pago param em 2024.** `PLANOS["pago"]["temporadas"]` é
`list(range(2015, 2025))`, o que exclui 2025 e 2026 — justamente a temporada
corrente que motiva metade desta seção. Assinar o plano e não mexer nessa linha
entrega dez anos de história e nenhum jogo do ano em curso.

### `seasons[].end` não diz quando a temporada acaba

A primeira versão desta seção sugeria comparar a data de extração com o fim da
temporada, tirado de `leagues`. **Não funciona, e falha justamente em copa.** O
payload de 10/08/2026 para a Copa do Brasil:

```
2023   21/02 .. 24/09   encerrada
2024   20/02 .. 10/11   encerrada
2025   18/02 .. 21/12   encerrada
2026   17/02 .. 05/08   <- em andamento, nas quartas de final
```

As três encerradas acabam entre setembro e dezembro; a corrente afirma 05/08 e o
torneio segue vivo depois disso. O motivo é que **`end` só alcança até onde o
chaveamento já foi sorteado** — as rodadas futuras de copa não têm data, então o
campo cresce conforme o torneio avança. O discriminador está no próprio payload:
`league.type` é `Cup` na Copa do Brasil e `League` na Série A, e liga de pontos
corridos publica o calendário inteiro na largada, o que torna o `end` dela
confiável.

Tratar `end` como fim real congelaria a copa exatamente nas fases que mais
interessam — quartas, semi e final —, e o sintoma seria classificação e artilharia
paradas sem nada acusar.

O teste honesto é o subproduto do fato, e não o cadastro: **há jogo com status
fora de `ENCERRADO` nesse par (liga, temporada)?** Isso sai do `fixtures_liga`,
que a gente já extrai. Mesma lição do `bronze_coachs`, aplicada a um campo que
parecia inofensivo — e vale como aviso geral: em competição de mata-mata,
qualquer campo de calendário é provisório até a final.

### O bloqueador que faria a orquestração rodar em silêncio — RESOLVIDO

Este era o mais grave de todos, e o que respondia "posso dar play e confiar?" com
um não. Descrito em 17/08/2026 e **corrigido em 09/09/2026**; o registro fica
porque o modo de falha é sutil e alguém pode reintroduzi-lo.

A onda 3 sai de `_fixtures_de()`, que lê `data/raw/fixtures_liga/**` **do disco**
e filtra `status.short ∈ {FT, AET, PEN}`. Junte isso ao `ja_extraido`:

1. em janeiro a Série A 2026 é extraída e o arquivo grava 380 jogos, quase todos
   com status `NS`;
2. a onda 3 enfileira só os que já estavam encerrados **naquele instante**;
3. o `ja_extraido` vê que o arquivo existe e nunca mais pergunta à API;
4. os resultados das rodadas seguintes nunca entram no arquivo.

Consequência: **a fila da onda 3 nunca cresce.** A execução diária roda, gasta
perto de zero requisição, imprime "Nada pendente — data/raw completo para o
escopo atual" e repete isso até dezembro. Sem erro, sem alarme, sem log
suspeito — só a tela mostrando que a rodada do fim de semana não chegou.

O que escondeu isso até agora: nossos `fixtures_liga` são de temporadas
encerradas. A contagem de status nos 9 arquivos é `{FT: 1725, AET: 1, PEN: 20}`
— **zero `NS`**. O bug nunca teve chance de aparecer, e não apareceria em nenhum
teste que usasse os dados atuais como fixture.

É por isso que `fixtures_liga` está em `temporada_aberta` na tabela de
mutabilidade, e por isso "a temporada acabou?" é respondida pelo próprio arquivo
(existe jogo fora de `ENCERRADO`?) e não por `seasons[].end`.

**O que tranca isso agora:** `teste_fila_cresce_durante_a_temporada`, no
`testes_extrator.py`. Ele monta um calendário sintético com 100 de 380 jogos
encerrados, exige 400 tarefas na onda 3, vira mais 100 para `FT` e exige que a
fila cresça para 800. Sem rede, sem cota. Um teste que falha é mais barato que
uma temporada inteira de dados que não chegaram.

### Por onde a solução deve passar

**Implementado em 09/09/2026**, e o texto abaixo continua descrevendo o
raciocínio porque ele é o que explica as escolhas. O
`ja_extraido` deixou de ser a única palavra sobre a fila e passou a conviver com
a validade, que compara a idade do arquivo — que já está gravada em `_meta.extraido_em`, sem precisar de
campo novo — contra uma política declarada por dataset, do mesmo jeito que
`SEM_DADO` e `PRIORIDADE_LIGA` já declaram as outras exceções. A política é o que
a tabela acima descreve.

**O requisito é fidelidade ao presente SEM perda**, e essa combinação exclui a
solução óbvia. Substituir o arquivo dá fidelidade e perde: o `coachs` já removeu
uma passagem que tínhamos (Chapecoense, ver acima), e uma sobrescrita a teria
levado embora sem registro. Então re-extração precisa ser **união**, não troca —
o dado novo entra, o antigo permanece, e a decisão de qual vale fica no bronze,
onde é versionada e testável.

Isso é uma inversão em relação à primeira versão desta seção, que recomendava
sobrescrever sem snapshot por simplicidade. Simplicidade não vale a perda.

Três restrições que qualquer desenho tem que respeitar:

- **Sobrescrever é perda, e o glob não perdoa acumular no lugar errado.** `data/`
  é gitignored, e o source lê `data/raw/{name}/**/*.json` — então largar o arquivo
  antigo ao lado do novo dentro do glob faz o bronze somar as duas versões. Isso
  só é seguro se alguém deduplicar depois.

  **Correção do que esta linha afirmava:** dizia que `extraido=2026-08-17.json`
  viraria coluna pelo hive partitioning. **Não vira.** O DuckDB lê `chave=valor`
  de componentes de DIRETÓRIO, não do nome do arquivo — medido ao implementar.
  No layout final, `transfers/team=147/extraido=<data>.json`, o `team` vira
  coluna e o `extraido` não. Não faz falta: a data já está em `_meta.extraido_em`,
  que é de onde o bronze sempre a leu.
- **Política "sempre" mais `while True` é laço infinito.** O `main()` recalcula
  `pendentes()` a cada volta. Se a validade de `transfers` for literalmente
  "sempre re-extrair", a tarefa volta à fila depois de salva e a execução gasta o
  orçamento inteiro no mesmo endpoint. A validade tem que comparar contra a
  **âncora de tempo do início da execução**, não contra "sempre".
- **O orçamento passa a ter duas partes.** Hoje ele cobre uma fila que só
  encurta. Com re-extração ele cobre uma parcela fixa que volta toda execução, e
  a fila nova disputa o que sobra. No Free isso é apertado: 2 requisições
  cumulativas mais 3 por liga-temporada corrente já comem uma fração visível das
  100.

### A garantia vem de teste, não de promessa

O pedido foi "quero dar play e ter os dados corretos". Palavra de quem escreveu
não vale nada nisso; o que vale é que **quase tudo aqui é testável sem gastar uma
requisição**, porque a fila é função de disco e de relógio, não da rede.

| o que provar | como, sem API |
|---|---|
| a fila cresce durante a temporada | reescrever os status de um `fixtures_liga` real para deixar só as 10 primeiras rodadas em `FT` e o resto em `NS`, salvar como temporada corrente, e afirmar que `pendentes()` tem 100 jogos × 4. Virar mais 10 rodadas e afirmar que cresceu. |
| não há laço infinito | rodar `main()` com o `buscar` trocado por um que devolve payload falso, orçamento pequeno, e afirmar que termina e que nenhuma tarefa foi salva duas vezes na mesma execução |
| a validade vence na hora certa | função pura com `agora` injetado; mexer no `extraido_em` de um arquivo e conferir se a tarefa aparece |
| a conta fecha antes de gastar | `extrair.py --simular`, que imprime o que **iria** pedir, agrupado por dataset e política, com o custo total |

O `--simular` é o que se olha antes de dar play: conta que não faz sentido na tela
não vai fazer sentido na cota.

**O que não dá para testar sem pagar:** a janela de acomodação pós-apito. Nossos
jogos mais novos são de 2024 e foram extraídos em 2026 — não existe partida fresca
para medir. Enquanto isso, carência conservadora (só enfileira jogo encerrado há
mais de N horas), porque perder algumas horas de atualidade é reversível e gravar
nota incompleta para sempre não é. A medição de verdade é o primeiro trabalho do
dia 1 do plano pago: extrair um jogo recém-terminado, extrair de novo 24h depois,
comparar.

## A ordem da fila vale meio dia

A fila era montada por id de liga, o que colocava a **Série B 2024 inteira — uma
temporada ainda intocada, 152 requisições — atrás de 86 pedidos do estadual**,
dos quais metade voltaria vazia. `PRIORIDADE_LIGA` inverte isso: competição mais
informativa primeiro, e o que não está na lista vai para o fim.

Os quatro endpoints do mesmo jogo continuam saindo juntos, de propósito: um jogo
completo vale mais que quatro jogos pela metade, porque as telas só acendem
quando o jogo fecha.

## Layout do raw

```
data/raw/<dataset>/season=<ano>/league=<id>/fixture=<id>.json
```

O padrão `chave=valor` não é decoração: o DuckDB lê isso como *hive
partitioning* e transforma os diretórios em colunas. `season` e `league` chegam
aos models de graça, sem estarem no payload.

Cada arquivo guarda a resposta inteira mais um bloco `_meta`:

```json
{"_meta": {"dataset": ..., "endpoint": ..., "params": {...}, "extraido_em": ...}}
```

O `params` é indispensável: os quatro endpoints por jogo **não devolvem o
`fixture_id` no corpo**. Sem esse bloco, `fixture_statistics`, `fixture_events`,
`fixture_lineups` e `fixture_players` seriam inutilizáveis.

## Camadas

```
data/raw/*.json            JSON cru, imutável
  ↓ dbt (read_json direto, sem etapa de carga)
bronze                     1 model por endpoint, só desaninha
  ↓
silver                     universal: fato de partida, dimensões
  ↓
gold                       marts prontos para consumo
  ↓
FastAPI → React
```

O dbt lê o JSON direto pelo `external_location` do `dbt-duckdb`, com um único
template servindo os 12 datasets:

```yaml
external_location: "read_json('../data/raw/{name}/**/*.json', union_by_name := true, hive_partitioning := true)"
```

O nome declarado em `sources.yml` **é** o nome do diretório, porque o `{name}`
vira parte do caminho. Um `s` a mais quebra tudo.

### Por que silver universal

O `silver_partida_time` tem uma linha por time por jogo — 3.492 linhas para
1.746 partidas. O formato longo faz recorte casa/fora virar um `where` e junção
com o adversário virar um join simples. No formato largo (`gols_casa`/
`gols_fora`) toda consulta repetiria o mesmo `case`.

Nenhum filtro de clube nessa camada. Quando a base crescer para o futebol
brasileiro inteiro, o silver não muda uma linha; nascem novos marts ao lado.

### Uma lição aprendida na prática

O primeiro mart de campanha nasceu como `gold_coritiba_campanha`, filtrando o
clube dentro do model. Ele só se revelou mal modelado quando apareceu o
consumidor: a API precisava de `/times/{id}/campanha` para qualquer time.

**O gold pode agregar de um jeito específico, mas filtrar por entidade é
trabalho de quem consulta.** Construir o consumidor cedo é o que revela isso.

## Particularidades do dado

**`fixtures` é subconjunto exato de `fixtures_liga`.** Os 168 jogos do Coritiba
estão inteiramente dentro dos 1.746. Alimentar o silver com os dois dobraria os
pontos dele sem nenhum erro aparecer. O silver lê só do `fixtures_liga`; o
`assert_silver_duas_linhas_por_jogo` tranca essa porta.

**Classificação não descreve mata-mata.** O Coritiba terminou a fase de grupos
do Paranaense 2022 em segundo e foi campeão. As duas coisas são verdade —
`posicao` responde a primeira, `resultado_final` responde a segunda.

**A API conta só a fase regular na classificação.** Comparar nossa conta com o
`standings` oficial acusou 19 divergências, todas no estadual: a API contava 11
jogos e nós 17, porque incluíamos o mata-mata. Com o filtro de fase, zero
divergência. O `assert_classificacao_bate_com_api` guarda isso.

**Quem passou num confronto empatado** sai de três mecanismos em cascata:
agregado de gols, pênaltis, e — quando nem isso resolve — presença numa fase
posterior. O terceiro cobre gol fora, melhor campanha e sorteio sem precisar
modelar nenhuma dessas regras: o próprio calendário conta.

**`bronze_coachs` não serve para desempenho de técnico.** As datas vêm sempre no
dia 01, com `fim` nulo em passagens já encerradas e meses inteiros sem ninguém.
Use `bronze_fixture_lineups`, que diz quem estava no banco naquele jogo. Regra
geral: prefira a fonte que é subproduto do fato à que é cadastro.

E há um segundo motivo, pior que o primeiro: **o `coachs` reescreve o passado.**
A mesma requisição (`team=147`) em 10/08 e em 17/08/2026 devolveu 7 técnicos nas
duas vezes, mas a carreira do Mozart veio diferente — e não por acréscimo:

```
- Atlético Goianiense  2023-03-01 .. 2023-05-01     + Atletico Goianiense  2023-03-01 .. 2023-04-01
- CSA                  2020-09-01 .. 2021-04-01     + CSA                  2021-01-01 .. 2021-04-01
- CSA                  2021-08-01 .. 2022-06-01
- Chapecoense          2021-04-01 .. 2021-05-01
- Cruzeiro             2021-06-01 .. 2021-08-01     + Cruzeiro              2021-06-01 .. 2021-07-01
- Coritiba             2024-11-01 .. (aberta)       + Coritiba              2025-01-01 .. (aberta)
```

Passagens **encerradas** mudaram de data de fim, duas do CSA colapsaram em uma,
a da Chapecoense **desapareceu**, e o início da passagem atual andou dois meses.
Só a normalização de nome ("Guarani SP" → "Guarani Campinas") é benigna.

A consequência não é sobre qualidade de dado, é sobre **reprodutibilidade**:
qualquer número tirado do `coachs` muda entre extrações sem que nada no nosso
código mude. Um gráfico de passagens de técnico não reproduz o print da semana
anterior, e o culpado não estaria em lugar nenhum do repositório. É o argumento
mais forte para o `gold_tecnico_desempenho` continuar saindo do lineup.

E hoje isso é inofensivo por sorte merecida: `bronze_coachs` não é referenciado
por **nenhum** model — só aparece no `schema.yml` e num comentário do
`gold_tecnico_desempenho` explicando por que não é usado. A regra "prefira a
fonte que é subproduto do fato à que é cadastro" foi escrita por causa das datas
no dia 01, sem ninguém saber da reescrita; ela nos protegeu de um risco que não
havia sido descoberto. Vale como argumento a favor de decidir por princípio e não
só por sintoma.

**Estadual é raso na API, e não só o Paranaense.** Para a liga 606 os endpoints
`fixture_statistics` e `fixture_players` voltam **vazios** — 24 e 23 arquivos
extraídos, nenhuma linha — e o lineup vem sem `grid`, então não há campinho
posicionado. Só eventos e nomes de escalação existem. A Copa do Brasil vem pela
metade: 3 de 8 jogos sem estatística, 6 de 8 sem dado de jogador.

**A generalização veio depois, da flag de cobertura.** Esta seção dizia "o
Paranaense é raso", como se fosse peculiaridade de uma competição. Consultando o
`/leagues` das outras, o padrão é o do estadual: **Mineiro, Gaúcho, Baiano,
Catarinense e Paranaense declaram só evento e escalação em todas as temporadas de
2020 a 2026.** As exceções são o Paulista A1, completo desde 2020, e o Carioca,
que virou completo em 2025.

Isso muda a expectativa para o plano pago: campinho posicionado e estatística de
jogo vão existir nos nacionais, na Libertadores e na Sul-Americana, e **não** na
maior parte dos estaduais. Uma tela que dependa disso precisa do selo de
"análise detalhada" e não de aviso do que falta — ver *Onde a cobertura parcial
deve aparecer*.

Nada disso é bug do pipeline: os arquivos crus estão vazios em `data/raw`. Os
dois pares do estadual estão em `SEM_DADO` e a fila os pula — ver *Vazio não é o
mesmo que faltando*. A Copa do Brasil **não** entra na lista: lá o vazio é
parcial, e pular perderia os jogos que têm dado.

**Artilharia não é derivável da nossa base.** A onda 3 cobre só os jogos do
Coritiba, então gols em Palmeiras × Flamengo não existem aqui. O
`/players/topscorers` resolve com 1 requisição por liga-temporada.

**Cor de time não vem da API.** O `team.colors` do lineup é a cor do uniforme
daquele jogo — o Coritiba aparece como `#ffffff`. Para tematizar por clube seria
preciso uma tabela curada, provavelmente um seed do dbt.

**Substituição inverte o que os nomes sugerem.** Nos eventos de tipo `subst`, o
campo `player` é quem **sai** e `assist` é quem **entra**. Verificado nas 580
substituições da base: em 580 de 580 o "assist" era reserva na escalação, e em
577 o "player" era titular (as 3 restantes são reservas que entraram e depois
saíram). O `gold_partida_evento` resolve isso na coluna `papel_relacionado`,
para a tela não precisar saber da peculiaridade.

**Contador nulo na fonte significa zero.** A API nunca escreve `0` num campo de
contagem: em 2.021 atuações com minutos, `gols = 0` aparece **zero vez**, contra
1.859 nulos e 162 positivos. O mesmo payload traz `conceded: 0` explícito para o
goleiro, ou seja, ela sabe emitir zero quando quer — em contador ela usa nulo.

A prova de que não é bloco de estatística faltando: entre quem atuou 60+
minutos, `passes` é nulo em **0%** dos casos. Se a API estivesse omitindo a
estatística daquele jogador, passe cairia junto. Ele nunca cai, então o nulo em
gols (89,8%), chutes (52,7%) e desarmes (34,9%) é "não aconteceu".

Sem `coalesce`, `sum` de tudo-nulo devolve nulo e o zagueiro que nunca marcou
aparece com gols vazio — e qualquer soma que o envolva desaparece junto. A
exceção conhecida é `duelos`, nulo em 5,5% de quem jogou 60+ minutos: ali é
mesmo "não registrado", e o efeito de tratar como zero é subestimar, nunca
inventar.

**A cobertura de transferências da fonte tem buracos, e não é defasagem.** O
SofaScore mostra Wallisson Luiz saindo do Coritiba em 31/07/2026 por 510K €; nós
não temos essa linha. A investigação descartou as hipóteses fáceis: extraímos em
10/08, dez dias *depois* do movimento, e a transferência mais recente que a API
nos deu para o clube é de 30/07 — não há **nada** em 31/07 no payload.

Batemos com o SofaScore em todos os outros movimentos do período (Willian
Oliveira, Thalisson, Geovane Meurer, Brian Ocampo). Só esse falta. **É lacuna do
provedor**, não do nosso pipeline — a API-Football e o SofaScore usam fontes
diferentes.

**Reextraímos em 17/08/2026 para testar a hipótese de defasagem, e ela caiu.** O
payload novo trouxe exatamente uma linha a mais que o de 10/08, e nenhuma a
menos:

```
+ 2026-08-05  Iury Castilho  Return from loan  Sport Recife -> Coritiba
```

Ou seja: a fonte **mexeu** na base do Coritiba nesses sete dias e, mexendo,
continuou sem o Wallisson Luiz. Antes o argumento era ausência ("não temos");
agora é evidência positiva ("ela atualizou e ainda não tem"). Uma terceira
extração não vai mudar isso.

O retorno do Iury Castilho, que a versão anterior desta seção listava como
faltando junto do Wallisson, portanto **existe** — com data 05/08 e não 30/07
como o SofaScore mostra. O ciclo fecha internamente, porque o empréstimo de ida
está na nossa base (29/01/2026, Coritiba → Sport Recife). O que resta entre as
duas fontes é divergência de **data**, não de existência: as duas concordam que
o movimento aconteceu e discordam em cinco dias.

Registrado porque parece bug e não é: alguém vai reinvestigar achando que a
extração ficou velha. Ela não ficou — foi refeita, e o resultado está acima.

**Imagem de estádio não é confiável.** O `venue.image` vem no payload e existe
para 151 dos 153 clubes, mas a fonte **troca fotos**. `venues/11531.png` é
anunciada como Neo Química Arena e entrega o Maracanã. Numa amostra de 30
clubes, comparando hashes, dois grupos de estádios diferentes compartilhavam a
mesma imagem — cerca de 1 em 10 errada.

Fluminense e Flamengo dividirem a foto do Maracanã é correto; o Corinthians
apontar para ela não é. Por isso a foto ficou como **miniatura de 220px** ao
lado do nome, e não como fundo do cabeçalho: em destaque seria uma afirmação
falsa, em miniatura é ambiente. O nome, a cidade e a capacidade — esses sim
confiáveis — é que são o conteúdo.

Havia também um motivo aritmético: a imagem tem 600x450 e o cabeçalho chega a
1.500px. Ampliar 2,5 vezes embaça, e nenhum ajuste de CSS resolve.

**O mesmo `player_id` vem com grafias diferentes entre partidas.** "Nathan" e
"Nathan Mendes", "Baralhas" e "Gabriel Baralhas", "Daniel" e "Danielzinho" — são
36 jogadores na base. O id é estável; o nome não.

Isso partiu o `gold_jogador_temporada` ao meio por muito tempo. O model usava
`group by all`, que inclui toda coluna não agregada — inclusive `jogador_nome`.
A temporada do jogador virava **duas linhas**, cada uma com parte dos jogos:

```
Nathan         São Paulo 2023   1 jogo   95 min
Nathan Mendes  São Paulo 2023   1 jogo    — min
```

O sintoma era silencioso: nenhum total geral mudava, porque a soma das duas
linhas continuava certa. Quebrava a leitura por jogador e, pior, as taxas por 90
minutos — uma linha ficava com os minutos e a outra com zero.

A correção é agregar o nome com `max()`, e `max` e não `any_value` por dois
motivos: precisa ser determinístico, e quando uma grafia é prefixo da outra o
máximo alfabético é justamente a forma mais completa. O
`assert_jogador_temporada_grao_unico` tranca o grão.

Vale a regra geral: **coluna descritiva não entra em chave de agrupamento**. Com
`group by all`, qualquer texto que a fonte escreva de dois jeitos vira uma linha
extra.

**`player_id = 0` é o desconhecido da fonte**, não um jogador. São 8 pessoas
diferentes sob o mesmo id no `gold_jogador_temporada`. Volume pequeno, mas
qualquer ranking por jogador deveria excluí-lo.

**O gol contra é creditado ao time que se beneficia, mas guarda o autor
adversário.** Murillo, do Corinthians, aparece sob "Coritiba". A consequência é
assimétrica e vale registrar: somar gols por **time** é seguro — bate com o
placar em 168 de 168 times-jogo conferidos —, enquanto somar por **jogador**
exige excluir `Own Goal`, senão o autor recebe crédito por um gol do adversário.

**Assistência não existe em toda competição.** A fonte marca passe decisivo em
71% dos gols da Série A 2022 e 60% da de 2023, e em **zero** na Copa do Brasil e
no Paranaense — em todos os gols, de todos os times. Não é um ataque que nunca
teve assistência: é a competição que não tem o dado.

Por isso o `gold_gol_origem` carrega `assistencia_registrada` e devolve as
colunas de assistência **nulas** onde ela é falsa. Zero ali seria indistinguível
de "ninguém assistiu", que é afirmação que o dado não sustenta. É o mesmo
princípio do rótulo por quartil: não afirmar o que a fonte não carrega.

**Entre duas colunas que respondem o mesmo, prefira a de cobertura maior.** O
`gold_escalacao` tem `titular`, vindo do lineup, e `entrou_do_banco`, vindo do
`fixture_players`. O segundo tem o nome mais óbvio para "entrou do banco" e está
**0% preenchido no Paranaense** e 50% na Copa do Brasil, enquanto `titular` está
100% em todas as ligas. Usar o nome óbvio jogou os 28 gols do estadual para
"autor desconhecido" — a soma continuava fechando com o total, e o erro só
aparecia na distribuição. É a mesma família do `bronze_coachs`: prefira a fonte
mais próxima do fato.

**A escalação vem com coordenadas.** O `grid` do lineup traz `"linha:coluna"` —
`1:1` é o goleiro, e a linha cresce em direção ao ataque. Isso significa que
desenhar o campinho **não exige codificar formação nenhuma**: o 4-2-3-1 e o
3-5-2 se posicionam sozinhos. Só o titular tem `grid`; reserva vem nulo.

**Estatística de jogador é 90% ruído fora do Coritiba.** O `fixture_players`
devolve os **dois** times de cada partida, e a onda 3 só cobre jogos do Coxa.
O resultado são 671 jogadores na base, mas:

```
317 jogadores com  1 jogo
292 jogadores com  2-3
 24 com 4-10 · 22 com 11-25 · 16 com 26+
```

Os 62 jogadores do Coritiba somam 986 atuações; os 617 adversários somam 978 no
total. Agregar isso como "estatística de carreira" seria enganoso — o Hulk
aparece com uma partida. Qualquer tela sobre jogador precisa mostrar
`jogos_com_dado` e filtrar amostra mínima.

Para uma base real de jogadores existe o `/players?league&season`, que devolve a
temporada inteira de todos independentemente de adversário. Ele **pagina** —
algo como 30 páginas por liga-temporada, ~270 requisições para os 9 pares. São
3 dias de cota Free, ou minutos no plano pago.

**`fixture_players` inclui quem não entrou.** São 902 das 2.923 linhas: jogador
relacionado que ficou no banco, com `minutos` nulo. Qualquer contagem de "jogos"
precisa decidir se conta **relacionamento** ou **minutos em campo** — o Henrique
foi relacionado 52 vezes e jogou 35. Por isso `gold_jogador` tem as duas
colunas, e a nota média é ponderada por jogos com minutos.

Consequência menos óbvia: `arg_max(team_id, minutos)` devolve **nulo** para quem
nunca entrou, porque `arg_max` ignora linhas com a chave nula. Isso deixou 217
de 880 jogadores sem clube e derrubou a listagem inteira na validação do
Pydantic. Sempre `coalesce` na chave de ordenação do `arg_max`.

**Artilharia repete os números de quem trocou de clube.** No `topscorers`, um
jogador transferido vem com duas entradas no array `statistics` e a API **copia
o mesmo bloco** sob os dois times. O Tiquinho Soares em 2023 aparece como
Botafogo 33 jogos / 17 gols e Santos 32 jogos / 17 gols — ele não jogou no
Santos naquele ano, e 33 + 32 seria impossível em 38 rodadas.

Somar daria 34 gols a quem fez 17. A própria ranking da API o lista com 17, o
que confirma que o total é o **máximo**, não a soma. O `gold_artilheiro`
consolida com `max` e marca os afetados em `teve_mais_de_um_clube`. São 4 em
176 — e o erro seria invisível, apareceria como um artilheiro inventado no topo.

## Concorrência: por que Postgres entra depois

O DuckDB aceita **ou** um processo escrevendo **ou** vários lendo. Isso já
apareceu na prática: a UI aberta impede o `dbt build`, e a API aberta também.

Para desenvolvimento, a API abrir em `read_only` resolve. Quando a aplicação for
para o ar e o pipeline rodar junto, a saída é separar papéis: DuckDB transforma,
Postgres serve. Não é redundância — o Postgres é ruim em ler 770 JSONs
aninhados, e o DuckDB é ruim em servir leitura concorrente. Cada um onde é forte.

**Transferências duplicam e misturam dois campos.** O mesmo jogador com o mesmo
destino aparece em dias consecutivos — 55 linhas de 1.020 — porque a API
reprocessa e regrava; ficamos com a data mais antiga. E o campo `type` guarda a
modalidade (`Loan`, `Free`) **e o valor** (`€ 1.5M`, `€ 500K`) no mesmo lugar,
separados no gold em `tipo` e `valor_eur`.

Detalhe que confunde na tela: as transferências vão até **julho de 2026**,
enquanto os jogos param em 2024 por limitação do plano. É o único dado do
projeto que alcança o presente, e a seção avisa isso em texto.

## ML: o que foi tentado e por que parou

O `ml/treinar.py` treina um classificador de resultado (V/E/D) sobre o
`gold_features_partida` e registra tudo no MLflow. O resultado, com o split
temporal 2022-2023 → 2024:

```
baseline "mandante vence"    0,517
regressao logistica          0,517    empatou
gradient boosting            0,461    ficou abaixo
```

**Duas coisas estavam erradas, e sao independentes.**

A primeira foi minha: aquele split treina 72% em Serie A e testa 72% em Serie B
— ligas diferentes, e 25 dos 106 times do teste nunca aparecem no treino. A
avaliacao era ininterpretavel.

A segunda sobrevive a correcao. Com recorte limpo (so Serie A, treina 2022,
testa 2023) o baseline faz 0,462 e a logistica 0,470 — oito milesimos em 370
partidas, ou seja ruido. **As features nao carregam sinal alem do mando.**

O gargalo e volume: 740 linhas de treino sao 370 partidas. O plano Pro libera
2015 em diante, o que daria ~4.500 partidas so de Serie A — uma ordem de
grandeza a mais. Somado as features de estatistica da onda 3, ai existe
experimento de verdade.

Ate la, o script fica como o que ele e: o experimento que estabeleceu o baseline
e mostrou que as features atuais nao o superam. Num portfolio isso vale mais que
um numero inflado por vazamento.

Detalhe metodologico que vale manter: o script **quebra** se aparecer NaN nas
features, em vez de imputar. Preencher com a mediana em silencio esconderia
mudanca no mart.

## Arquitetura de dois bancos

O DuckDB aceita **ou** um processo escrevendo **ou** vários lendo. Isso é
tolerável no desenvolvimento — a API abre em `read_only` e quem roda o dbt fecha
o resto — e deixa de ser quando a aplicação está no ar e o pipeline transforma
enquanto alguém navega.

A saída não foi trocar de banco, foi separar papéis. O **DuckDB transforma**,
porque lê 770 JSONs aninhados sem esforço e o Postgres não. O **Postgres serve**,
porque aguenta leitura concorrente e o DuckDB não. Cada um onde é forte.

**A cópia usa a extensão `postgres` do próprio DuckDB.** O `sincronizar.py` dá
`ATTACH` no Postgres como se fosse um banco local e roda
`create table pg.x as select * from wh.x` dentro do motor, em bloco. Sem CSV
intermediário, sem laço em Python, sem conversão de tipo na mão — `date`
continua date e `boolean` continua boolean do outro lado.

Detalhe que custou uma tentativa: **o modo read-only vale para a conexão
inteira**, e todo banco anexado herda. Abrir o warehouse com `read_only=True` e
anexar o Postgres faz o `CREATE` ser recusado. Abrir o warehouse em escrita
resolveria e tomaria o lock exclusivo durante a cópia — justamente o que a
separação existe para evitar. A solução é uma conexão **em memória** no meio:
o warehouse entra read-only, o Postgres entra gravável.

**Só as 30 tabelas que a API lê são copiadas**, e a lista sai de `api/main.py`
por regex. Bronze e silver ficam no DuckDB: são insumo de transformação e
ninguém os consulta pela tela. Derivar a lista em vez de mantê-la à mão mata o
modo de falha mais chato — endpoint novo, sincronia esquecida, e a tela quebra
só no ambiente com Postgres, onde ninguém desenvolve.

### O que o mesmo SQL não garante

A API atende os dois bancos com consultas idênticas, o que só é possível porque
ela não calcula: o que sobra é `select … where … order by`, que é ANSI. Mas
"mesmo SQL" não é "mesmo resultado", e três diferenças apareceram:

1. **Parâmetro sem tipo inferível.** `(? is null or season = ?)` funciona no
   DuckDB e o Postgres responde `could not determine data type of parameter $2`.
   Precisa de `cast(? as integer)`.
2. **`%` literal.** O psycopg trata `%` como marcador, então
   `like '%' || ? || '%'` explode. Escapar para `%%` **antes** de trocar `?` por
   `%s` — na ordem inversa o `%s` novo viraria `%%s`.
3. **`year()` não existe no Postgres.** Use `extract(year from ...)`.

Nenhuma delas aparece na compilação ou no `dbt build`. Daí o
`verificar_bancos.py`, que bate status e corpo das 39 rotas nos dois bancos —
foi ele que achou as três, e mais uma coisa que ninguém procurava (ver
*Ordenação sem desempate*, abaixo).

## Ordenação sem desempate muda o resultado

Onze rotas tinham `ORDER BY` que não definia ordem total. O sintoma óbvio é
cosmético — as linhas saem em ordem diferente em cada banco — mas o real não é:
em `/transferencias` o empate caía **no corte do `limit 60`**, e cada motor
escolhia linhas diferentes para entrar na resposta.

Isso nunca foi um problema "de Postgres". A mesma consulta, no mesmo banco, pode
devolver ordens diferentes entre execuções — só ninguém tinha reparado porque o
DuckDB é estável na prática com dado pequeno. A regra que ficou está no
`CLAUDE.md`: todo `ORDER BY` termina com uma coluna que identifica a linha.

## Dagster: o bloqueio era o dbt-core, não só o Python

A versão anterior desta seção dizia que o `dagster-dbt` não roda em Python 3.14
e que por isso o Dagster ficaria para o docker-compose. Estava certa e
**incompleta**: subir para 3.13 não bastou.

O `dagster-dbt 0.29.18` declara `Requires-Dist: dbt-core<1.12,>=1.7`, e o
projeto usava 1.12.0. Mesmo em 3.13 o pip continuava resolvendo para o
`dagster-dbt 0.10.9`, de 2021 — que não tem `@dbt_assets`. **O pip nunca falha
nesse caminho**, ele só desce silenciosamente até achar algo que caiba.

A decisão foi fixar `dbt-core==1.11.13` na imagem do pipeline, e ela só foi
tomada depois de testar: o projeto inteiro rodou em 1.11.13 dentro de um
container descartável, 173 passos e zero erro. Sem esse teste, seria trocar um
bloqueio conhecido por um risco desconhecido.

**Por que valeu o downgrade em vez de chamar `dbt build` por subprocess.** A
alternativa entregaria a automação — que é o valor operacional — mas não o
grafo. Com o `dagster-dbt`, cada um dos 45 models vira asset: dá para ver quais
marts dependem de quê, materializar só um ramo, e ler o resultado dos testes
como metadado. Num projeto cujo ponto é justamente a linhagem, o grafo não é
enfeite.

O agendamento nasce **ligado** (`default_status=RUNNING`). O padrão do Dagster é
criar parado, o que faz sentido em produção compartilhada e não aqui, onde subir
o serviço já é a declaração de que se quer o pipeline rodando.

## Onde a cobertura parcial deve aparecer

A home já abriu explicando cota de API, ondas de extração e percentual de
cobertura, com uma seção inteira sobre as "duas profundidades" da base. Estava
honesto e estava errado: quem abre um app de futebol quer ver futebol, e como o
dado chegou ali é problema de quem construiu.

A regra que ficou: **a ressalva mora onde muda uma decisão de leitura**, não na
porta de entrada. Ao lado do número que ela afeta, dentro das análises; no
`cuidado` do verbete no glossário; e como selo do que existe — "análise
detalhada" numa competição que tem lance a lance — em vez de aviso do que falta.
Competição sem detalhe simplesmente não mostra selo.

A diferença é de enquadramento e importa para onde o projeto vai: quando a base
cobrir todos os clubes, o selo vira o normal em vez da exceção, sem mudar uma
linha. Uma seção "olha o que falta" na abertura envelheceria mal e transformaria
a limitação no assunto principal de um app que não é sobre ela.

## Cobertura contada dentro do grupo mede outra coisa

O `gold_gols_por_periodo` calculava `jogos_com_evento` como
`count(distinct fixture_id)` no mesmo `group by` das faixas de 15 minutos. Isso
não responde "quantos jogos foram analisados" e sim "em quantos jogos houve gol
NESTA faixa" — número menor, plausível, e silenciosamente errado.

A tela lia a primeira faixa e anunciava **"13 de 38 jogos com lances extraídos"
numa temporada 38 de 38**: subestimava a própria base em três vezes. Nada
acusava, porque 13 é um número perfeitamente possível.

A correção é calcular a cobertura fora do grupo, num CTE que conta as partidas
do time com lance extraído independente de faixa. Vale para qualquer mart com
recorte: **se o denominador entra no `group by` junto com o recorte, ele deixa
de ser denominador.** O `assert_cartao_fecha_com_disciplina` tranca isso
comparando a cobertura entre dois marts que a calculam por caminhos diferentes.

## Lições de visualização

Duas correções que valem para os próximos gráficos.

**O gráfico de evolução com as 20 linhas iguais era ilegível.** Num campeonato
de 20 times as trajetórias se cruzam a cada rodada e o resultado é emaranhado.
A correção não foi de estilo, foi de **recorte**: mostrar uma história por vez,
com a linha escolhida em destaque e as outras como fundo apagado.

**E ele era alto demais.** Um viewBox quase quadrado esticado até os 1500px do
container vira um bloco de 700px de altura para mostrar uma curva. Gráfico de
linha quer viewBox largo e baixo mais um teto de largura — e a sobra à direita
é lugar para resumo, não para vazio.

**Vocabulário:** os rótulos dizem "4 primeiros" e "4 últimos", não "G4" e "zona
de rebaixamento". Quem classifica e quem cai muda por competição e por ano; o
Paranaense tem 12 times e outro formato. Rótulo descritivo funciona em qualquer
competição sem afirmar regra que o dado não carrega. Mesma disciplina do aviso
na tela de arbitragem.

## Ordem planejada do que falta

Esta lista já esteve duplicada — Dagster e Postgres apareciam duas vezes, em
ordens contrárias, resíduo de duas edições. Foi consolidada; se ela voltar a ter
o mesmo item em dois lugares, o de baixo é o antigo.

**O roteiro original acabou.** Onda 3 completa, telas esgotando o que a base
tem, Postgres servindo, docker-compose de pé e Dagster orquestrando. O que
sobrou depende de dinheiro ou é escolha de produto.

1. **Política de re-extração** — o único item da lista que **não** depende de
   dinheiro, e que virou pré-requisito dos itens 2 e 4. Hoje o `ja_extraido`
   trata disco como definitivo e nada é reconferido; `transfers` e `coachs` mudam
   toda semana, e a temporada corrente vai mudar todo dia. O mapa completo, já
   medido contra a API, está em *Extraído não é o mesmo que definitivo*, junto
   com o esboço da solução e as duas restrições que ela tem que respeitar.
   Enquanto não existir, "rodar a extração" e "atualizar a base" são coisas
   diferentes, e só a primeira acontece.
2. **Tela de status atual** — pedido explícito, e uma das mais importantes
   quando a API for paga. Mostra jogo ao vivo, próxima partida e situação na
   tabela em tempo real. Depende de endpoints que hoje não extraímos
   (`fixtures?live`, `fixtures?next`) e da janela de temporadas do plano pago,
   já que o Free para em 2024. **Depende também do item 1**: uma tela de tempo
   real sobre um cache que nunca expira mostra o passado com cara de presente,
   que é pior que não ter a tela.
3. **Retomar o ML** — bloqueado por volume, e **só o plano pago resolve**.
   Atenção a um erro que esteve escrito aqui: a versão anterior dizia "plano Pro
   *e/ou* onda 3 completa". A segunda condição nunca valeu. A onda 3 sempre
   cobriu apenas os jogos do Coritiba, então fechá-la deixa a estatística
   disponível em 6,8% das linhas do `gold_features_partida` — 10% mesmo no
   recorte de Série A. Feature presente em um décimo das linhas não treina nada.
4. **Escopo maior na extração** — **já decidido e medido**, ver *O escopo do plano
   pago, decidido e medido*: 13 competições, 107 pares (liga, temporada), backfill
   de ~61.000 requisições ou cerca de 8 dias. O reconhecimento de cobertura foi
   feito em 17/08/2026 e custou 3 requisições.

   Correção do que esta linha dizia antes: **"o `extrair.py` já está preparado"
   era otimista demais.** O mecanismo das ondas é, de fato, indiferente a como o
   conjunto de pares apareceu — isso continua verdade. Mas duas coisas quebram na
   virada, e as duas estão detalhadas em *Extraído não é o mesmo que definitivo*:
   o modo `ligas` não gera `coachs` nem `transfers` (apaga a página de
   transferências), e `PLANOS["pago"]["temporadas"]` para em 2024 (não alcança a
   temporada corrente). São três linhas de conserto, não uma reescrita — mas
   precisam ser feitas antes, não descobertas depois.

   E o modo `ligas` não expressa o que se quer de verdade. "Todas as ligas que
   esses clubes disputam" é um **fechamento**: das competições saem os times, dos
   times saem outras competições. Hoje só existe lista fixa. O caminho barato é
   `/leagues?team={id}`, uma requisição por clube, que devolve toda competição
   daquele clube — o fechamento sai medido em vez de suposto.
5. **Produto.** A lacuna mais visível é **comparar dois clubes lado a lado** —
   usa a largura da base, então vale para os 153 times sem ressalva de amostra.
   Depois disso, o que sobra no gold sem consumidor são colunas soltas
   (`comentario` do evento, `tipo_bruto` da transferência, `interceptacoes`),
   nada que sustente uma tela.

Condicionado ao plano pago: `/players` completo sobe para o topo, porque deixa
de custar 3 dias de cota e passa a custar minutos. Ele **pagina** (~30 páginas
por liga-temporada) — o `apifootball` já sabe lidar, basta marcar
`paginado=True` na `Tarefa`.
