import { Link } from "react-router-dom";

import type { ProximaPartida } from "../api";

/**
 * Os proximos jogos, ou nada.
 *
 * DEVOLVE null QUANDO NAO HA JOGO, de proposito. No plano Free a base para em
 * 2024 e todas as temporadas em disco estao encerradas, entao esta secao seria
 * um retangulo vazio em toda pagina de clube. Sumir e mais honesto que anunciar
 * "nenhum jogo agendado", que soaria como informacao sobre o calendario quando
 * na verdade e informacao sobre a nossa extracao.
 *
 * Recebe os dados por prop em vez de buscar sozinho: quem chama ja tem o hook, e
 * assim este componente nao tem hook nenhum — nao ha como colocar um abaixo de
 * um early return por engano.
 *
 * JOGO EM ANDAMENTO ENTRA AQUI. O mart filtra por "nao terminou", nao por "nao
 * comecou", entao um jogo rolando aparece no topo. Por isso a data da vez ao
 * selo "ao vivo" quando o status indica bola rolando: nesse momento a hora de
 * inicio deixou de ser a informacao util.
 */

/** Status em que a bola esta rolando agora. ET e prorrogacao, P e penaltis. */
const AO_VIVO = new Set(["1H", "HT", "2H", "ET", "BT", "P", "LIVE", "INT", "SUSP"]);

/** "2026-09-12T21:30:00+00:00" -> "12/09, 18:30" no fuso de quem le. */
function quando(iso: string) {
  const d = new Date(iso);
  const dia = d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return `${dia}, ${hora}`;
}

export default function ProximosJogos({
  jogos,
  titulo = "Próximos jogos",
}: {
  jogos: ProximaPartida[] | null;
  titulo?: string;
}) {
  if (!jogos || jogos.length === 0) return null;

  return (
    <section>
      <h3 className="secao-titulo">{titulo}</h3>
      <ul className="prox-lista">
        {jogos.map((j) => {
          const aoVivo = AO_VIVO.has(j.status);
          return (
            <li key={j.fixture_id} className="prox-item">
              <span className="prox-quando">
                {aoVivo ? (
                  <span className="prox-vivo">ao vivo</span>
                ) : (
                  quando(j.data_hora_utc)
                )}
              </span>

              <span className="prox-confronto">
                <span className="prox-mando">
                  {j.mando === "casa" ? "em casa contra" : "fora contra"}
                </span>
                {j.adversario_logo && (
                  <img src={j.adversario_logo} alt="" className="prox-escudo" />
                )}
                <Link to={`/times/${j.adversario_id}`}>{j.adversario_nome}</Link>
              </span>

              <span className="prox-onde">
                {j.league_nome}
                {j.rodada ? ` · ${j.rodada}` : ""}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
