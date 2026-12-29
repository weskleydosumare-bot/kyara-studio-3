package br.com.kyara.studio3;

import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

final class StudioClient {
    private static final int PORT = 18796;
    private static final int MAX_RESPONSE = 1_500_000;
    private final String host;
    private final String fingerprint;
    private final String token;
    private final SSLSocketFactory sockets;

    StudioClient(String host, String fingerprint, String token) throws Exception {
        if (!isPrivate(host) || !fingerprint.matches("[0-9a-f]{64}") ||
                (token != null && !token.matches("[A-Za-z0-9_-]{43}"))) {
            throw new IOException("Código de pareamento inválido.");
        }
        this.host = host;
        this.fingerprint = fingerprint;
        this.token = token;
        byte[] pin = new byte[32];
        for (int i = 0; i < pin.length; i++) {
            pin[i] = (byte) Integer.parseInt(fingerprint.substring(i * 2, i * 2 + 2), 16);
        }
        X509TrustManager trust = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
                throw new CertificateException("Esta conexão autentica o PC.");
            }

            @Override public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
                if (chain == null || chain.length != 1) throw new CertificateException("Identidade do PC indisponível.");
                try {
                    chain[0].checkValidity();
                    byte[] actual = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                    if (!MessageDigest.isEqual(pin, actual)) throw new CertificateException("Identidade do PC mudou.");
                } catch (CertificateException e) {
                    throw e;
                } catch (Exception e) {
                    throw new CertificateException("Falha ao verificar a identidade do PC.", e);
                }
            }

            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        SSLContext ssl = SSLContext.getInstance("TLS");
        ssl.init(null, new TrustManager[]{trust}, null);
        sockets = ssl.getSocketFactory();
    }

    private static boolean isPrivate(String host) {
        if (!host.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")) return false;
        String[] parts = host.split("\\.");
        int[] ip = new int[4];
        for (int i = 0; i < 4; i++) {
            ip[i] = Integer.parseInt(parts[i]);
            if (ip[i] > 255 || !Integer.toString(ip[i]).equals(parts[i])) return false;
        }
        return ip[0] == 10 || ip[0] == 172 && ip[1] >= 16 && ip[1] <= 31 ||
                ip[0] == 192 && ip[1] == 168 || ip[0] == 100 && ip[1] >= 64 && ip[1] <= 127;
    }

    static StudioClient pair(String code, String deviceName) throws Exception {
        String[] pieces = code.trim().split("\\|", -1);
        if (pieces.length != 5 || !"KIARA2".equals(pieces[0]) || !"18796".equals(pieces[2]) ||
                !pieces[4].matches("[A-Za-z0-9_-]{43}")) throw new IOException("Código de pareamento inválido.");
        StudioClient candidate = new StudioClient(pieces[1], pieces[3], null);
        JSONObject reply = candidate.call("/operacao/parear",
                new JSONObject().put("pairing", pieces[4]).put("name", deviceName));
        candidate.requireStudio(reply);
        return new StudioClient(pieces[1], pieces[3], reply.getString("token"));
    }

    JSONObject stored() throws Exception {
        return new JSONObject().put("host", host).put("fingerprint", fingerprint).put("token", token);
    }

    JSONObject state() throws Exception {
        JSONObject result = call("/operacao/estado", null);
        requireStudio(result);
        result.getJSONObject("studio");
        return result;
    }

    private void requireStudio(JSONObject result) throws IOException {
        if (!"Kyara Studio 3".equals(result.optString("product")) ||
                !Boolean.FALSE.equals(result.opt("simulation"))) {
            throw new IOException("A central precisa ser a Kyara Studio 3 com Android ativo.");
        }
    }

    JSONObject call(String path, JSONObject body) throws Exception {
        HttpsURLConnection connection = (HttpsURLConnection)
                new URL("https", host, PORT, path).openConnection(Proxy.NO_PROXY);
        connection.setSSLSocketFactory(sockets);
        // O endereço é fixo e a identidade do certificado já é conferida pelo TrustManager.
        connection.setHostnameVerifier((requested, session) -> host.equals(requested));
        connection.setConnectTimeout(2600);
        connection.setReadTimeout(3600);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        connection.setRequestProperty("Accept", "application/json");
        if (token != null) connection.setRequestProperty("Authorization", "Bearer " + token);
        try {
            if (body != null) {
                byte[] encoded = body.toString().getBytes(StandardCharsets.UTF_8);
                connection.setRequestMethod("POST");
                connection.setRequestProperty("Content-Type", "application/json");
                connection.setFixedLengthStreamingMode(encoded.length);
                connection.setDoOutput(true);
                try (OutputStream out = connection.getOutputStream()) { out.write(encoded); }
            }
            int status = connection.getResponseCode();
            if (status == 401) throw new IOException(token == null ?
                    "Código inválido ou expirado." : "Pareamento revogado");
            InputStream raw = status == 200 ? connection.getInputStream() : connection.getErrorStream();
            if (raw == null) throw new IOException("A central retornou HTTP " + status + ".");
            try (InputStream in = raw; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                for (int count; (count = in.read(buffer)) != -1;) {
                    if (out.size() + count > MAX_RESPONSE) throw new IOException("Resposta grande demais.");
                    out.write(buffer, 0, count);
                }
                JSONObject response = new JSONObject(out.toString("UTF-8"));
                if (status != 200) throw new IOException(response.optString("error", "Pedido recusado pela central."));
                return response;
            }
        } finally {
            connection.disconnect();
        }
    }

    void command(String action) throws Exception {
        JSONObject request = new JSONObject().put("action", action);
        JSONObject prepared = call("/operacao/preparar", request);
        String confirmation = prepared.getString("confirmation");
        if (!confirmation.matches("[A-Za-z0-9_-]{32}") || prepared.getInt("expires_in") != 30)
            throw new IOException("Confirmação inválida.");
        JSONObject reply = call("/operacao/confirmar", request.put("confirmation", confirmation));
        if (!"verificado".equals(reply.optString("status"))) throw new IOException("A central não confirmou a ação.");
    }
}
