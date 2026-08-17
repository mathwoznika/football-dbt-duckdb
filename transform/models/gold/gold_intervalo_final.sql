-- Como o jogo estava no intervalo x como terminou.
-- Grao: (time, competicao, temporada, situacao no intervalo).
--
-- O gold_desempenho_por_tempo ja respondia PARTE disto: ele guarda viradas,
-- reacoes, vantagens empatadas e vantagens perdidas — que sao quatro das nove
-- combinacoes possiveis. Faltavam as outras cinco, e principalmente faltava a
-- forma: quatro numeros espalhados em colunas nao se leem como uma matriz.
--
-- Aqui cada situacao de intervalo vira uma linha e o desfecho vira coluna,
-- entao a tela desenha a grade direto:
--
--     intervalo      V    E    D
--     vencendo      33    8    7
--     empatando     24   21   21
--     perdendo       5    7   42
--
-- Fica claro de relance o que quatro colunas soltas escondiam: perder no
-- intervalo praticamente decide o jogo (42 derrotas em 54), e empatar no
-- intervalo e quase um sorteio.
--
-- NAO DEPENDE DA ONDA 3: o placar do intervalo vem no proprio fixture. Cobre
-- os 1.746 jogos e os 153 times.

with jogos as (

    select * from {{ ref('silver_partida_time') }}
    -- jogo sem placar de intervalo nao entra na conta (sao 2 na base)
    where gols_pro_1t is not null and gols_contra_1t is not null

),

classificado as (

    select
        *,
        case
            when gols_pro_1t > gols_contra_1t then 'vencendo'
            when gols_pro_1t = gols_contra_1t then 'empatando'
            else 'perdendo'
        end as situacao_1t,
        -- ordem numerica para o front nao precisar ordenar texto, mesma
        -- convencao do gold_gols_por_periodo
        case
            when gols_pro_1t > gols_contra_1t then 1
            when gols_pro_1t = gols_contra_1t then 2
            else 3
        end as ordem_situacao
    from jogos

)

select
    time_id,
    time_nome,
    league_id,
    league_nome,
    season,
    situacao_1t,
    ordem_situacao,

    count(*)                                          as jogos,
    sum(case when resultado = 'V' then 1 else 0 end)  as vitorias,
    sum(case when resultado = 'E' then 1 else 0 end)  as empates,
    sum(case when resultado = 'D' then 1 else 0 end)  as derrotas,

    sum(pontos)                                       as pontos,
    round(100.0 * sum(pontos) / (count(*) * 3), 1)    as aproveitamento_pct,

    -- Quantos pontos essa situacao daria se o jogo acabasse no intervalo. Posto
    -- ao lado dos pontos reais, mostra o que o segundo tempo deu ou tirou
    -- naquela situacao especifica — o gold_desempenho_por_tempo so tem o total.
    sum(case when situacao_1t = 'vencendo' then 3
             when situacao_1t = 'empatando' then 1
             else 0 end)                              as pontos_se_acabasse_no_1t

from classificado
group by all
