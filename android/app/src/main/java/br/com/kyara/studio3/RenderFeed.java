package br.com.kyara.studio3;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;

final class RenderFeed {
    static final String ADDRESS = "https://kiara-android-online.onrender.com/v1/state";
    private static final int MAX_BYTES = 1_500_000;
    private static final ZoneId BRASILIA = ZoneId.of("America/Sao_Paulo");
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm");
    private static final Pattern NUMBER = Pattern.compile("[0-9]{3,5}");

    static final class Draw {
        final String label;
        final String date;
        final String status;
        final List<String> prizes;

        Draw(String label, String date, String status, List<String> prizes) {
            this.label = label;
            this.date = date;
            this.status = status;
            this.prizes = prizes;
        }
    }

    final List<Draw> live;
    final List<Draw> history;
    final List<Draw> agenda;
    final String checkedAt;
    final String revision;

    private RenderFeed(JSONObject state) throws JSONException {
        JSONArray liveRows = state.getJSONArray("live");
        JSONArray historyRows = state.getJSONArray("history");
        JSONArray schedule = state.getJSONArray("agenda");
        JSONArray withdrawals = state.has("withdrawals") ? state.getJSONArray("withdrawals") : null;
        Set<String> withdrawn = new HashSet<>();
        if (withdrawals != null) {
            for (int i = 0; i < withdrawals.length(); i++) {
                JSONArray identity = withdrawals.getJSONArray(i);
                withdrawn.add(identity(identity.getString(0), OffsetDateTime.parse(identity.getString(1))));
            }
        }
        // Uma retirada pode estar só no histórico, com uma cópia antiga em "live", ou vice-versa.
        collectWithdrawals(historyRows, withdrawn);
        collectWithdrawals(liveRows, withdrawn);
        live = draws(liveRows, withdrawn, true);
        history = draws(historyRows, withdrawn, true);
        agenda = draws(schedule, withdrawn, false);
        checkedAt = date(OffsetDateTime.parse(state.getString("checked_at")));
        revision = liveRows + "|" + historyRows + "|" + schedule + "|" + withdrawals;
    }

    static RenderFeed fetch() throws IOException, JSONException {
        HttpsURLConnection connection = (HttpsURLConnection) URI.create(ADDRESS).toURL().openConnection();
        connection.setConnectTimeout(4500);
        connection.setReadTimeout(7000);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        connection.setRequestProperty("Accept", "application/json");
        try {
            if (connection.getResponseCode() != 200) throw new IOException("Servidor Render indisponível.");
            try (InputStream in = connection.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                for (int count; (count = in.read(buffer)) != -1;) {
                    if (out.size() + count > MAX_BYTES) throw new IOException("Resposta do Render grande demais.");
                    out.write(buffer, 0, count);
                }
                return parse(out.toString(StandardCharsets.UTF_8.name()));
            }
        } finally {
            connection.disconnect();
        }
    }

    static RenderFeed parse(String json) throws IOException, JSONException {
        JSONObject state = new JSONObject(json);
        if (state.optInt("schema") != 1 || !"kiara-online".equals(state.optString("service")) ||
                !Boolean.TRUE.equals(state.opt("ready"))) {
            throw new IOException("O servidor Render ainda não está pronto.");
        }
        try {
            return new RenderFeed(state);
        } catch (DateTimeParseException error) {
            throw new IOException("Horário inválido no servidor Render.", error);
        }
    }

    private static OffsetDateTime drawTime(JSONObject row) {
        try {
            return OffsetDateTime.parse(row.optString("draw_at"));
        } catch (DateTimeParseException error) {
            return null;
        }
    }

    private static void collectWithdrawals(JSONArray rows, Set<String> withdrawn) {
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null || !excluded(row)) continue;
            OffsetDateTime at = drawTime(row);
            if (at != null) withdrawn.add(identity(row.optString("game"), at));
        }
    }

    private static List<Draw> draws(JSONArray rows, Set<String> withdrawn, boolean results) {
        List<Draw> draws = new ArrayList<>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null || excluded(row)) continue;
            String game = row.optString("game");
            if (!"rio".equals(game) && !"look".equals(game) && !"federal".equals(game)) continue;
            String label = row.optString("label").trim();
            if (label.isEmpty()) continue;
            OffsetDateTime at = drawTime(row);
            if (at == null || results && withdrawn.contains(identity(game, at))) continue;

            List<String> numbers = new ArrayList<>();
            if (results) {
                JSONArray prizes = row.optJSONArray("prizes");
                int maximum = "federal".equals(game) ? 5 : 7;
                if (prizes == null || prizes.length() == 0 || prizes.length() > maximum) continue;
                for (int position = 0; position < prizes.length(); position++) {
                    String number = prizes.optString(position, "");
                    numbers.add(NUMBER.matcher(number).matches() ? number : "");
                }
                if (numbers.stream().noneMatch(number -> !number.isEmpty())) continue;
            }
            draws.add(new Draw(label, row.optString("date", date(at)), row.optString("status"), numbers));
        }
        return draws;
    }

    private static boolean excluded(JSONObject row) {
        String status = row.optString("status").toLowerCase(Locale.ROOT);
        JSONObject publication = row.optJSONObject("publication");
        JSONObject verification = row.optJSONObject("verification");
        String action = publication == null ? "" : publication.optString("action");
        return row.optBoolean("withdrawn") || row.optBoolean("canceled") ||
                (!row.isNull("canceled_at") && !row.optString("canceled_at").isEmpty()) ||
                "conflict".equals(row.optString("position_state")) ||
                status.contains("conflito") || status.contains("cancelad") || status.contains("retirad") ||
                "withdraw".equals(action) || "retirado".equals(action) ||
                (verification != null && "conflito".equals(verification.optString("status")));
    }

    private static String identity(String game, OffsetDateTime time) {
        // Mesma regra do coletor do Render. A Coruja pode aparecer às 21:20 ou 21:30.
        if ("rio".equals(game) || "look".equals(game)) {
            ZonedDateTime local = time.atZoneSameInstant(BRASILIA);
            return game + "|" + local.toLocalDate() + "|" + local.getHour();
        }
        return game + "|" + time.toInstant();
    }

    private static String date(OffsetDateTime time) {
        return time.atZoneSameInstant(BRASILIA).format(DATE);
    }
}
