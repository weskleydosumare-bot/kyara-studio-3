package br.com.kyara.studio3;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.res.ColorStateList;
import android.content.res.AssetFileDescriptor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final int BG = Color.rgb(13, 20, 33);
    private static final int PANEL = Color.rgb(22, 38, 59);
    private static final int TEXT = Color.rgb(242, 247, 254);
    private static final int MUTED = Color.rgb(174, 196, 220);
    private static final int MINT = Color.rgb(44, 228, 192);
    private static final int GOLD = Color.rgb(255, 200, 86);
    private static final String WAITING_VIDEO = "kiara/espera.mp4";
    private static final String RESULTS_VIDEO = "kiara/resultados.mp4";
    private static final String OPENING_VIDEO = "kiara/vinhetas/abertura.mp4";
    private static final String CLOSING_VIDEO = "kiara/vinhetas/encerramento.mp4";
    private static final String[] NAMES = {"", "Avestruz", "Águia", "Burro", "Borboleta", "Cachorro", "Cabra",
            "Carneiro", "Camelo", "Cobra", "Coelho", "Cavalo", "Elefante", "Galo", "Gato", "Jacaré", "Leão",
            "Macaco", "Porco", "Pavão", "Peru", "Touro", "Tigre", "Urso", "Veado", "Vaca"};
    private static final String[] ANIMALS = {"", "avestruz", "aguia", "burro", "borboleta", "cachorro", "cabra",
            "carneiro", "camelo", "cobra", "coelho", "cavalo", "elefante", "galo", "gato", "jacare", "leao",
            "macaco", "porco", "pavao", "peru", "touro", "tigre", "urso", "veado", "vaca"};

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final ExecutorService renderNetwork = Executors.newSingleThreadExecutor();
    private final Map<Integer, Drawable.ConstantState> icons = new LinkedHashMap<>();
    private final Set<String> videos = new HashSet<>();
    private StudioClient client;
    private JSONObject state;
    private JSONArray history;
    private RenderFeed renderFeed;
    private TextView connection;
    private LinearLayout content;
    private LinearLayout navigation;
    private LinearLayout score;
    private ScrollView scroll;
    private StudioVideo portrait;
    private String portraitAsset = "";
    private String rendered = "";
    private EditText draftField;
    private String draft;
    private String draftDay;
    private String draftRevision;
    private boolean active;
    private boolean pending;
    private boolean online;
    private boolean destroyed;
    private boolean renderPending;
    private boolean renderFailed;
    private String pcProblem = "";
    private int page;
    private final Runnable tick = this::poll;
    private final Runnable renderTick = this::pollRender;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        for (String asset : new String[]{WAITING_VIDEO, RESULTS_VIDEO, OPENING_VIDEO, CLOSING_VIDEO}) {
            try (AssetFileDescriptor file = getAssets().openFd(asset)) {
                if (file.getLength() > 0) videos.add(asset);
            } catch (java.io.IOException ignored) { }
        }
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        LinearLayout root = column();
        root.setBackgroundColor(BG);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        setContentView(root);
        LinearLayout heading = row();
        heading.setPadding(dp(18), dp(12), dp(18), dp(5));
        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.kyara);
        heading.addView(logo, new LinearLayout.LayoutParams(dp(36), dp(36)));
        TextView title = text("KYARA STUDIO 3", 19, TEXT, true);
        title.setPadding(dp(8), 0, 0, 0);
        heading.addView(title);
        root.addView(heading);
        connection = text("Consultando o Render…", 13, MUTED, false);
        connection.setPadding(dp(20), 0, dp(20), dp(8));
        connection.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        root.addView(connection);
        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        content = column();
        content.setPadding(dp(16), dp(8), dp(16), dp(16));
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        navigation = row();
        navigation.setPadding(dp(4), dp(4), dp(4), dp(6));
        root.addView(navigation);
        showPage(0);
        operation(() -> PairingStore.load(this), stored -> {
            if (stored != null) {
                try {
                    client = new StudioClient(stored.getString("host"), stored.getString("fingerprint"), stored.getString("token"));
                } catch (Exception error) {
                    pcProblem = "Refaça o pareamento no computador.";
                }
            }
        });
    }

    @Override protected void onStart() {
        super.onStart();
        active = true;
        if (!pending) poll();
        pollRender();
        if (page == 0 && state != null) refreshLive(true);
    }

    @Override protected void onStop() {
        active = false;
        ui.removeCallbacks(tick);
        ui.removeCallbacks(renderTick);
        detachPortrait();
        super.onStop();
    }

    @Override protected void onDestroy() {
        destroyed = true;
        ui.removeCallbacksAndMessages(null);
        network.shutdownNow();
        renderNetwork.shutdownNow();
        super.onDestroy();
    }

    private interface Work<T> { T run() throws Exception; }
    private interface Apply<T> { void accept(T result); }

    private <T> void operation(Work<T> work, Apply<T> apply) {
        if (destroyed) return;
        if (pending) { ui.postDelayed(() -> operation(work, apply), 180); return; }
        pending = true;
        network.execute(() -> {
            try {
                T data = work.run();
                ui.post(() -> {
                    if (destroyed) return;
                    pending = false;
                    apply.accept(data);
                    schedule(900);
                });
            } catch (Exception error) {
                ui.post(() -> {
                    if (destroyed) return;
                    pending = false;
                    String message = error instanceof java.io.IOException ? error.getMessage() :
                            "Não foi possível concluir. Confira a conexão e o código do PC.";
                    connection.setText(message);
                    schedule(3000);
                });
            }
        });
    }

    private void schedule(long delay) {
        ui.removeCallbacks(tick);
        if (active && client != null) ui.postDelayed(tick, delay);
    }

    private void poll() {
        if (!active || client == null) return;
        if (pending) { schedule(500); return; }
        StudioClient target = client;
        pending = true;
        network.execute(() -> {
            JSONObject fresh = null;
            String problem = "Sem conexão com o PC. Tentando novamente…";
            try { fresh = target.state(); }
            catch (Exception failure) {
                if ("Pareamento revogado".equals(failure.getMessage())) problem = "Acesso revogado. Gere um novo código no PC.";
            }
            JSONObject reply = fresh;
            String message = problem;
            ui.post(() -> {
                if (destroyed) return;
                pending = false;
                if (client == target) {
                    boolean wasOnline = online;
                    online = reply != null;
                    pcProblem = online ? "" : message;
                    if (reply != null) {
                        state = reply.optJSONObject("studio");
                        stopRender();
                    } else if (wasOnline) pollRender();
                    refreshSource();
                }
                schedule(online ? 850 : 3000);
            });
        });
    }

    private void pollRender() {
        ui.removeCallbacks(renderTick);
        if (!active || online || renderPending) return;
        renderPending = true;
        renderNetwork.execute(() -> {
            RenderFeed feed = null;
            try { feed = RenderFeed.fetch(); }
            catch (Exception ignored) { }
            RenderFeed reply = feed;
            ui.post(() -> {
                renderPending = false;
                if (destroyed || online) return;
                renderFeed = reply;
                renderFailed = reply == null;
                refreshSource();
                if (active) ui.postDelayed(renderTick, 15_000);
            });
        });
    }

    private void stopRender() {
        ui.removeCallbacks(renderTick);
        renderFeed = null;
        renderFailed = false;
    }

    private void refreshSource() {
        if (online) {
            connection.setText("Conectado ao PC  ·  " + state.optString("Clock") + " BRT");
        } else if (renderFeed != null) {
            connection.setText("Render  ·  Consulta " + renderFeed.checkedAt + " BRT");
        } else {
            connection.setText(renderFailed ? "Render indisponível. Tentando novamente…" : "Consultando o Render…");
        }
        connection.setTextColor(online || renderFeed != null ? MINT : GOLD);
        if (page == 0) refreshLive(false);
        else if (page == 1) refreshAgenda(false);
        else if (page == 2) refreshHistory(false);
        else if (page == 4) refreshControls(false);
    }

    private int dp(int size) { return Math.round(size * getResources().getDisplayMetrics().density); }
    private LinearLayout column() { LinearLayout view = new LinearLayout(this); view.setOrientation(LinearLayout.VERTICAL); return view; }
    private LinearLayout row() { LinearLayout view = new LinearLayout(this); view.setGravity(Gravity.CENTER_VERTICAL); return view; }
    private TextView text(String value, int size, int color, boolean bold) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        if (bold) view.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return view;
    }
    private GradientDrawable background(int color) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(14));
        return shape;
    }
    private LinearLayout card(LinearLayout parent, String label) {
        LinearLayout layout = column();
        layout.setBackground(background(PANEL));
        layout.setPadding(dp(14), dp(12), dp(14), dp(12));
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.bottomMargin = dp(10);
        parent.addView(layout, params);
        if (!label.isEmpty()) layout.addView(text(label, 17, MINT, true));
        return layout;
    }
    private Button button(String label, Runnable action) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setText(label);
        button.setTextColor(TEXT);
        button.setBackgroundTintList(ColorStateList.valueOf(PANEL));
        button.setOnClickListener(v -> action.run());
        return button;
    }

    private void showPage(int next) {
        if (page == 3 && draftField != null) {
            draft = draftField.getText().toString();
            draftField = null;
        }
        detachPortrait();
        page = next;
        rendered = "";
        score = null;
        content.removeAllViews();
        navigation.removeAllViews();
        String[] tabs = {"Ao vivo", "Agenda", "Histórico", "Palpites", "Central"};
        for (int index = 0; index < tabs.length; index++) {
            int target = index;
            Button tab = button(tabs[index], () -> showPage(target));
            tab.setTextSize(11);
            tab.setPadding(0, 0, 0, 0);
            tab.setMinWidth(0);
            tab.setMinimumWidth(0);
            if (index == page) tab.setTextColor(MINT);
            navigation.addView(tab, new LinearLayout.LayoutParams(0, dp(48), 1));
        }
        scroll.scrollTo(0, 0);
        if (page == 0) refreshLive(true);
        if (page == 1) refreshAgenda(true);
        if (page == 2) refreshHistory(true);
        if (page == 3) showPicks();
        if (page == 4) refreshControls(true);
    }

    private void detachPortrait() {
        if (portrait != null) {
            if (portrait.getParent() instanceof LinearLayout) ((LinearLayout) portrait.getParent()).removeView(portrait);
            portrait = null;
        }
        portraitAsset = "";
    }

    private void setPortrait(String asset) {
        if (asset.equals(portraitAsset)) return;
        detachPortrait();
        if (!videos.contains(asset)) return;
        portrait = new StudioVideo(this, asset, true);
        portraitAsset = asset;
        content.addView(portrait, 0, new LinearLayout.LayoutParams(-1, dp(115)));
    }

    private JSONArray array(JSONObject object, String name) {
        JSONArray values = object == null ? null : object.optJSONArray(name);
        return values == null ? new JSONArray() : values;
    }

    private void refreshLive(boolean force) {
        if (score == null) { score = column(); content.addView(score); }
        if (!online) {
            detachPortrait();
            showRender(score, "Últimos resultados do Render", false, force);
            return;
        }
        boolean hidden = online && state != null && (state.optBoolean("Paused") || state.optBoolean("HidePrizes"));
        boolean results = online && state != null && "resultados".equals(state.optString("Scene"));
        boolean paused = online && state != null && state.optBoolean("Paused");
        setPortrait(active && online && !paused ? (results ? RESULTS_VIDEO : WAITING_VIDEO) : "");
        JSONObject focus = state == null ? null : state.optJSONObject("Focus");
        JSONObject pair = state == null ? null : state.optJSONObject("Pair");
        JSONObject next = state == null ? null : state.optJSONObject("Next");
        JSONArray rows = array(state, "Results");
        JSONArray bingo = array(state, "Bingo");
        String key = online + "|" + hidden + "|" + paused + "|" + results + "|" + focus + "|" + pair + "|" + next +
                "|" + rows + "|" + bingo + "|" + (state == null ? "" : state.optString("Stage"));
        if (!force && key.equals(rendered)) return;
        rendered = key;
        score.removeAllViews();
        if (state == null) return;
        if (paused) {
            card(score, "Exibição pausada").addView(text("A coleta continua no computador.", 14, MUTED, false));
            return;
        }
        if (results && focus != null) {
            showRound(score, focus, rows, bingo, hidden);
            if (pair != null) showRound(score, pair, rows, bingo, hidden);
        } else {
            LinearLayout waiting = card(score, next == null ? "Aguardando a próxima rodada" : "Próxima rodada");
            if (next != null) {
                waiting.addView(text(next.optString("Name") + "  ·  " + next.optString("Time"), 25, TEXT, true));
                if (next.optString("Source").startsWith("Estimativa")) waiting.addView(text("Horário estimado", 13, MUTED, false));
            }
            LinearLayout latest = card(score, "Primeiros prêmios de hoje");
            if (!hidden) for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row != null && row.optInt("Prize") == 1) prize(latest, 1, row, true);
            }
            if (latest.getChildCount() == 1) latest.addView(text(hidden ? "Prêmios ocultos" : "Aguardando resultados", 14, MUTED, false));
        }
        if (!results && !hidden && bingo.length() > 0) {
            JSONObject win = bingo.optJSONObject(0);
            if (win != null) card(score, "BINGO · 1º prêmio").addView(text(win.optString("Name") + "  ·  " +
                    win.optString("Number"), 18, GOLD, true));
        }
    }

    private void showRound(LinearLayout parent, JSONObject round, JSONArray rows, JSONArray bingo, boolean hidden) {
        LinearLayout box = card(parent, round.optString("Name") + "  ·  " + round.optString("Time"));
        JSONObject[] prizes = new JSONObject[8];
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null) continue;
            int position = row.optInt("Prize");
            if (position >= 1 && position <= 7 && round.optString("Name").equals(row.optString("Name")) &&
                    round.optString("Day").equals(row.optString("Day"))) prizes[position] = row;
        }
        for (int i = 1; i <= 7; i++) prize(box, i, hidden ? null : prizes[i], false);
        if (hidden || prizes[1] == null) return;
        // Centrais anteriores podem enviar todos os acertos do dia, inclusive repetidos.
        for (int i = 0; i < bingo.length(); i++) {
            JSONObject win = bingo.optJSONObject(i);
            if (win != null && win.optInt("Prize") == 1 && round.optString("Day").equals(win.optString("Day")) &&
                    round.optString("Name").equals(win.optString("Name")) &&
                    prizes[1].optString("Number").equals(win.optString("Number"))) {
                box.addView(text("BINGO · 1º prêmio · " + win.optString("Number"), 18, GOLD, true));
                break;
            }
        }
    }

    private void prize(LinearLayout parent, int position, JSONObject value, boolean roundLabel) {
        LinearLayout line = row();
        line.setMinimumHeight(dp(36));
        line.setPadding(0, dp(3), 0, dp(3));
        line.addView(text(roundLabel ? value.optString("Name") : position + "º", 13, MUTED, false),
                new LinearLayout.LayoutParams(dp(roundLabel ? 67 : 35), -2));
        String number = value == null ? "–––" : value.optString("Number");
        line.addView(text(number, 18, position == 1 ? GOLD : TEXT, true), new LinearLayout.LayoutParams(dp(78), -2));
        int group = value == null ? 0 : value.optInt("Group");
        if (group > 0 && group < ANIMALS.length) {
            Drawable.ConstantState icon = animalIcon(group);
            if (icon != null) {
                ImageView image = new ImageView(this);
                image.setImageDrawable(icon.newDrawable());
                image.setContentDescription(NAMES[group]);
                line.addView(image, new LinearLayout.LayoutParams(dp(35), dp(30)));
            } else {
                TextView badge = text(String.format(Locale.ROOT, "%02d", group), 13, MINT, true);
                badge.setGravity(Gravity.CENTER);
                line.addView(badge, new LinearLayout.LayoutParams(dp(35), dp(30)));
            }
            line.addView(text(NAMES[group], 13, TEXT, false), new LinearLayout.LayoutParams(0, -2, 1));
        } else line.addView(text("Aguardando", 13, MUTED, false));
        parent.addView(line);
    }

    private Drawable.ConstantState animalIcon(int group) {
        if (icons.containsKey(group)) return icons.get(group);
        try (InputStream in = getAssets().open("kiara/animals/" + ANIMALS[group] + ".png")) {
            Drawable drawable = Drawable.createFromStream(in, null);
            if (drawable != null) icons.put(group, drawable.getConstantState());
        } catch (Exception ignored) { icons.put(group, null); }
        return icons.get(group);
    }

    private void refreshAgenda(boolean force) {
        if (!online) {
            if (!renderChanged("agenda", force)) return;
            content.removeAllViews();
            LinearLayout box = card(content, "Agenda do Render");
            if (renderFeed == null) {
                box.addView(text(renderMessage(), 14, MUTED, false));
            } else if (renderFeed.agenda.isEmpty()) {
                box.addView(text("Agenda indisponível no Render.", 14, MUTED, false));
            } else {
                for (RenderFeed.Draw draw : renderFeed.agenda) {
                    box.addView(text(draw.date + "  ·  " + draw.label, 15, TEXT, false));
                }
            }
            return;
        }
        JSONArray schedule = array(state, "Schedule");
        String key = online + "|" + schedule;
        if (!force && key.equals(rendered)) return;
        rendered = key;
        content.removeAllViews();
        LinearLayout box = card(content, "Agenda");
        if (schedule.length() == 0) box.addView(text("Aguardando agenda da central.", 14, MUTED, false));
        else for (int i = 0; i < schedule.length(); i++) {
            JSONObject slot = schedule.optJSONObject(i);
            if (slot == null) continue;
            String kind = slot.optString("Source").startsWith("Estimativa") ? "  ·  estimado" : "";
            box.addView(text(slot.optString("Day") + "  " + slot.optString("Time") + "  ·  " +
                    slot.optString("Name") + kind, 15, TEXT, false));
        }
    }

    private void refreshHistory(boolean force) {
        if (!online) {
            showRender(content, "Histórico do Render", true, force);
            return;
        }
        String key = "pc|histórico|" + history;
        if (!force && key.equals(rendered)) return;
        rendered = key;
        content.removeAllViews();
        LinearLayout box = card(content, "Histórico do PC");
        box.addView(button("Consultar últimos 30 dias", () -> {
            if (!online || client == null) return;
            StudioClient target = client;
            operation(() -> target.call("/operacao/historico", null), reply -> {
                history = reply.optJSONArray("results");
                if (page == 2) showPage(2);
            });
        }));
        if (history == null || history.length() == 0) {
            box.addView(text("Sem resultados carregados.", 14, MUTED, false));
            return;
        }
        List<JSONObject> ordered = new ArrayList<>();
        for (int i = 0; i < history.length(); i++) {
            JSONObject result = history.optJSONObject(i);
            if (result != null) ordered.add(result);
        }
        ordered.sort(Comparator.<JSONObject, String>comparing(r -> r.optString("Day") + r.optString("Time")).reversed()
                .thenComparing(r -> r.optString("Name")).thenComparingInt(r -> r.optInt("Prize")));
        String prior = "";
        for (JSONObject result : ordered) {
            String draw = result.optString("Day") + "  ·  " + result.optString("Name") + "  ·  " + result.optString("Time");
            if (!draw.equals(prior)) { box.addView(text(draw, 15, MINT, true)); prior = draw; }
            box.addView(text(result.optInt("Prize") + "º  " + result.optString("Number") + "  ·  " +
                    result.optString("Origin"), 14, TEXT, false));
        }
    }

    private boolean renderChanged(String view, boolean force) {
        String key = "render|" + view + "|" + (renderFeed == null ? renderFailed : renderFeed.revision);
        if (!force && key.equals(rendered)) return false;
        rendered = key;
        return true;
    }

    private String renderMessage() {
        return renderFailed ? "Consulta indisponível. Tentando novamente." : "Buscando dados no Render.";
    }

    private void showRender(LinearLayout parent, String heading, boolean past, boolean force) {
        if (!renderChanged(heading, force)) return;
        parent.removeAllViews();
        LinearLayout header = card(parent, heading);
        if (renderFeed == null) {
            header.addView(text(renderMessage(), 14, MUTED, false));
            return;
        }
        List<RenderFeed.Draw> draws = past ? renderFeed.history : renderFeed.live;
        if (!past && draws.isEmpty() && !renderFeed.history.isEmpty()) {
            draws = renderFeed.history.subList(0, 1);
        }
        if (draws.isEmpty()) {
            header.addView(text("Nenhum resultado disponível no Render.", 14, MUTED, false));
        }
        for (RenderFeed.Draw draw : draws) {
            LinearLayout box = card(parent, draw.label);
            box.addView(text(draw.date, 14, MUTED, false));
            for (int i = 0; i < draw.prizes.size(); i++) {
                LinearLayout line = row();
                line.setMinimumHeight(dp(36));
                line.addView(text((i + 1) + "º", 13, MUTED, false), new LinearLayout.LayoutParams(dp(35), -2));
                String number = draw.prizes.get(i);
                line.addView(text(number.isEmpty() ? "–––" : number, 18, i == 0 ? GOLD : TEXT, true));
                box.addView(line);
            }
            if (!draw.status.isEmpty()) box.addView(text(draw.status, 13, MUTED, false));
        }
    }

    private void showPicks() {
        LinearLayout editor = card(content, "Meus palpites");
        editor.addView(text("Edite a mesma lista de hoje que aparece no PC.", 14, MUTED, false));
        if (state == null) {
            editor.addView(button("Conectar ao PC", () -> showPage(4)));
            return;
        }
        JSONObject picks = state.optJSONObject("Picks");
        if (picks == null) return;
        if (draft == null) {
            draft = picks.optString("Text");
            draftDay = state.optString("Day");
            draftRevision = picks.optString("Revision");
        }
        draftField = new EditText(this);
        draftField.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        draftField.setGravity(Gravity.TOP);
        draftField.setMinLines(5);
        draftField.setTextColor(TEXT);
        draftField.setHint("Ex.: Grupo 22, 0784 ou LOOK 09:20 6307");
        draftField.setText(draft);
        editor.addView(draftField);
        editor.addView(button("Salvar no PC", this::savePicks));
        editor.addView(button("Carregar a lista atual do PC", () -> {
            if (!online) { connection.setText("Aguarde a reconexão com o PC."); return; }
            new AlertDialog.Builder(this).setTitle("Carregar a lista do PC")
                    .setMessage("O texto aberto neste aparelho será substituído pela lista salva.")
                    .setNegativeButton("Cancelar", null)
                    .setPositiveButton("Carregar", (d, which) -> {
                        draftField = null;
                        draft = null;
                        showPage(3);
                    }).show();
        }));
    }

    private void savePicks() {
        if (!online || client == null) {
            connection.setText("Aguarde a reconexão. Seu texto continua no editor.");
            return;
        }
        StudioClient target = client;
        String value = draftField.getText().toString();
        String revision = draftRevision;
        String date = draftDay;
        operation(() -> target.call("/operacao/palpites", new JSONObject()
                .put("Text", value).put("Revision", revision).put("Date", date)), reply -> {
            state = reply.optJSONObject("studio");
            JSONObject picks = state.optJSONObject("Picks");
            String saved = picks.optString("Text");
            draftDay = state.optString("Day");
            draftRevision = picks.optString("Revision");
            if (page == 3 && draftField != null && value.equals(draftField.getText().toString())) {
                draftField.setText(saved);
                draft = saved;
            }
            JSONArray ignored = picks.optJSONArray("Ignored");
            connection.setText(ignored != null && ignored.length() > 0 ?
                    "Palpites salvos. Linhas sem leitura: " + ignored : "Palpites salvos no PC.");
        });
    }

    private void refreshControls(boolean force) {
        JSONObject systems = state == null ? null : state.optJSONObject("Status");
        String key = (client != null) + "|" + online + "|" + pcProblem + "|" + systems + "|" +
                (state == null ? "" : state.optBoolean("Paused") + "|" + state.optString("Mode"));
        if (!force && key.equals(rendered)) return;
        rendered = key;
        content.removeAllViews();
        LinearLayout pc = card(content, "Conexão com o computador");
        if (client == null) {
            if (!pcProblem.isEmpty()) pc.addView(text(pcProblem, 14, GOLD, false));
            pc.addView(button("Conectar ao PC", this::pair));
        } else {
            String status = pcProblem.isEmpty() ? "Reconectando ao PC" : pcProblem;
            pc.addView(text(online ? "Kyara Studio 3 conectada" : status, 15, online ? TEXT : GOLD, false));
            pc.addView(button("Esquecer aparelho", () -> new AlertDialog.Builder(this)
                    .setTitle("Esquecer pareamento").setMessage("Para cancelar também o acesso, revogue este aparelho no painel do PC.")
                    .setNegativeButton("Cancelar", null).setPositiveButton("Esquecer", (d, which) -> {
                        PairingStore.clear(this);
                        client = null;
                        state = null;
                        history = null;
                        draft = null; draftDay = null; draftRevision = null; draftField = null;
                        online = false;
                        pcProblem = "";
                        if (renderFeed == null) pollRender();
                        refreshSource();
                        showPage(4);
                    }).show()));
        }
        if (online && systems != null) {
            LinearLayout setup = card(content, "Estado da central");
            setup.addView(text("OBS  ·  " + systems.optString("obs", "Aguardando"), 14, TEXT, false));
            setup.addView(text("OCR  ·  " + systems.optString("ocr", "Aguardando"), 14, TEXT, false));
            setup.addView(text(systems.optString("youtube", "Aguardando transmissão"), 14, MUTED, false));
            LinearLayout output = card(content, "Exibição no PC");
            if (state.optBoolean("Paused")) output.addView(action("Retomar exibição", "desativar_emergencia"));
            else {
                output.addView(action("Voltar ao automático", "tela_programacao"));
                output.addView(action("Mostrar espera", "tela_aguardando"));
                output.addView(action("Mostrar resultados", "tela_resultados"));
                output.addView(action("Pausar exibição", "ativar_emergencia"));
            }
        }
        boolean opening = videos.contains(OPENING_VIDEO);
        boolean closing = videos.contains(CLOSING_VIDEO);
        if (opening || closing) {
            LinearLayout preview = card(content, "Vídeos da Kiara");
            if (opening) preview.addView(button("Abertura", () -> preview("Abertura", OPENING_VIDEO)));
            if (closing) preview.addView(button("Encerramento", () -> preview("Encerramento", CLOSING_VIDEO)));
        }
    }

    private Button action(String label, String operationName) {
        return button(label, () -> new AlertDialog.Builder(this).setTitle(label + "?")
                .setMessage("A ação vale para a saída da Kyara no PC.")
                .setNegativeButton("Cancelar", null)
                .setPositiveButton("Confirmar", (dialog, which) -> {
                    if (client == null || !online) return;
                    StudioClient target = client;
                    operation(() -> { target.command(operationName); return target.state(); }, reply -> {
                        state = reply.optJSONObject("studio");
                        connection.setText("Ação confirmada pela central.");
                        if (page == 4) refreshControls(true);
                    });
                }).show());
    }

    private void pair() {
        EditText code = new EditText(this);
        code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        code.setHint("Cole o código KIARA2");
        new AlertDialog.Builder(this).setTitle("Conectar ao PC")
                .setMessage("Abra Android e visual na Kyara Studio 3 do PC e gere o código.")
                .setView(code).setNegativeButton("Cancelar", null).setPositiveButton("Conectar", (d, which) -> {
                    String value = code.getText().toString();
                    connection.setText("Conferindo a identidade do PC…");
                    operation(() -> {
                        StudioClient paired = StudioClient.pair(value, android.os.Build.MODEL);
                        JSONObject snapshot = paired.state();
                        PairingStore.save(this, paired.stored());
                        return new Object[]{paired, snapshot};
                    }, result -> {
                        client = (StudioClient) result[0];
                        state = ((JSONObject) result[1]).optJSONObject("studio");
                        online = true;
                        pcProblem = "";
                        stopRender();
                        connection.setText("Conectado à Kyara Studio 3");
                        showPage(0);
                    });
                }).show();
    }

    private void preview(String label, String asset) {
        LinearLayout frame = column();
        frame.addView(new StudioVideo(this, asset, false), new LinearLayout.LayoutParams(-1, dp(230)));
        new AlertDialog.Builder(this).setTitle(label).setView(frame).setPositiveButton("Fechar", null).show();
    }
}
