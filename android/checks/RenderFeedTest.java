package br.com.kyara.studio3;

import org.json.JSONArray;
import org.json.JSONObject;
import java.io.IOException;
import java.util.Arrays;

public final class RenderFeedTest {
    public static void main(String[] args) throws Exception {
        JSONObject federal = draw("federal", "Federal", "2026-12-23T20:00:00-03:00")
                .put("prizes", new JSONArray(Arrays.asList("00001", "60302", "00003", "00004", "00005")));
        JSONObject look = draw("look", "LOOK", "2026-12-29T14:20:00-03:00")
                .put("prizes", new JSONArray().put("0074").put(JSONObject.NULL).put("0536"));
        JSONObject rio = draw("rio", "Rio", "2026-12-29T14:20:00-03:00")
                .put("prizes", new JSONArray().put("8267"));
        JSONObject conflict = draw("rio", "Rio em conferência", "2026-12-29T21:20:00-03:00")
                .put("prizes", new JSONArray().put("8888"))
                .put("verification", new JSONObject().put("status", "conflito"));
        JSONObject payload = new JSONObject()
                .put("schema", 1).put("service", "kiara-online").put("ready", true)
                .put("checked_at", "2026-12-29T20:47:00-03:00")
                .put("live", new JSONArray().put(look).put(rio).put(conflict))
                .put("history", new JSONArray().put(federal).put(rio))
                .put("agenda", new JSONArray().put(draw("look", "LOOK 21:20 · referência", "2026-12-29T21:20:00-03:00")))
                .put("withdrawals", new JSONArray().put(new JSONArray().put("rio").put("2026-12-29T17:20:00Z")));

        RenderFeed feed = RenderFeed.parse(payload.toString());
        check(feed.live.size() == 1, "Conflitos e retiradas devem ficar fora dos resultados.");
        check(feed.live.get(0).prizes.equals(Arrays.asList("0074", "", "0536")),
                "Preserve zeros e a posição que ainda não foi publicada.");
        check(feed.history.size() == 1 && feed.history.get(0).prizes.size() == 5, "Histórico Federal.");
        check("00001".equals(feed.history.get(0).prizes.get(0)), "Preserve a ordem do histórico.");
        check("LOOK 21:20 · referência".equals(feed.agenda.get(0).label), "Preserve a referência da agenda.");
        check("29/12/2026 20:47".equals(feed.checkedAt), "Horário da consulta em Brasília.");
        checkWithdrawals(payload);
        try {
            RenderFeed.parse(payload.put("ready", false).toString());
            throw new AssertionError("O app aceitou um servidor indisponível.");
        } catch (IOException expected) { }
        System.out.println("Contrato Render, retiradas e posições parciais aprovados.");
    }

    private static void checkWithdrawals(JSONObject payload) throws Exception {
        JSONObject coruja = draw("rio", "Coruja", "2026-12-29T21:20:00-03:00")
                .put("prizes", new JSONArray().put("0123"));
        JSONObject look = draw("look", "LOOK", "2026-12-29T21:20:00-03:00")
                .put("prizes", new JSONArray().put("0456"));
        JSONObject federal = draw("federal", "Federal", "2026-12-29T21:20:00-03:00")
                .put("prizes", new JSONArray().put("00123"));
        JSONObject previous = draw("rio", "Coruja anterior", "2026-12-28T21:20:00-03:00")
                .put("prizes", new JSONArray().put("9876"));
        JSONObject state = new JSONObject(payload.toString())
                .put("live", new JSONArray().put(coruja).put(look).put(federal))
                .put("history", new JSONArray().put(coruja).put(previous))
                .put("withdrawals", new JSONArray()
                        .put(new JSONArray().put("rio").put("2026-12-30T00:30:00Z"))
                        .put(new JSONArray().put("federal").put("2026-12-30T00:30:00Z")));
        RenderFeed explicit = RenderFeed.parse(state.toString());
        check(explicit.live.size() == 2 && "LOOK".equals(explicit.live.get(0).label)
                && "Federal".equals(explicit.live.get(1).label), "Retirada da Coruja às 21:30 vale para 21:20.");
        check(explicit.history.size() == 1 && "Coruja anterior".equals(explicit.history.get(0).label),
                "A retirada deve preservar a mesma rodada do dia anterior.");

        JSONObject removed = draw("rio", "Coruja", "2026-12-30T00:30:00Z")
                .put("publication", new JSONObject().put("action", "withdraw"));
        JSONObject canceled = draw("look", "LOOK", "2026-12-29T21:20:00-03:00")
                .put("status", "Resultado cancelado").put("prizes", new JSONArray().put("0456"));
        state.put("withdrawals", new JSONArray())
                .put("live", new JSONArray().put(coruja).put(canceled))
                .put("history", new JSONArray().put(look).put(removed));
        RenderFeed mixed = RenderFeed.parse(state.toString());
        check(mixed.live.isEmpty() && mixed.history.isEmpty(),
                "Retiradas e cancelamentos devem suprimir cópias antigas em ambas as listas.");
        check(mixed.agenda.size() == 1, "A referência da agenda deve permanecer visível.");
    }

    private static JSONObject draw(String game, String label, String date) throws Exception {
        return new JSONObject().put("game", game).put("label", label).put("draw_at", date);
    }

    private static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }
}
