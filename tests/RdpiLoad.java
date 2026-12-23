import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Run by android-load.py under app_process, without reinstalling the VPN. */
public final class RdpiLoad {
    private static HttpURLConnection request(String path) throws IOException {
        HttpURLConnection conn = (HttpURLConnection)
                new URL("https://speed.cloudflare.com/" + path).openConnection();
        conn.setConnectTimeout(6000);
        conn.setReadTimeout(15000);
        conn.setInstanceFollowRedirects(false);
        conn.setUseCaches(false);
        conn.setRequestProperty("Accept-Encoding", "identity");
        return conn;
    }

    private static void verifyExit(String expected) throws IOException {
        HttpURLConnection trace = request("cdn-cgi/trace");
        boolean found = false;
        try (BufferedReader in = new BufferedReader(new InputStreamReader(trace.getInputStream()))) {
            for (String line; (line = in.readLine()) != null; ) {
                if (line.equals("ip=" + expected)) found = true;
            }
        }
        if (!found) throw new IOException("unexpected VPN exit");
    }

    public static void main(String[] args) throws IOException {
        verifyExit(args[0]);
        boolean upload = args[1].equals("up");
        int size = args.length == 3 ? Integer.parseInt(args[2]) : (upload ? 3000000 : 8000000);
        if (size <= 0 || size > 8000000) throw new IllegalArgumentException("invalid size");
        byte[] buffer = new byte[32768];
        HttpURLConnection conn = request(upload ? "__up" : "__down?bytes=" + size);
        if (upload) {
            conn.setDoOutput(true);
            conn.setFixedLengthStreamingMode(size);
        }
        // Android ping -D reports wall time. Use a monotonic timer for throughput.
        long from = System.currentTimeMillis();
        long start = System.nanoTime();
        if (upload) {
            try (OutputStream out = conn.getOutputStream()) {
                for (int i = 0; i < size; i += buffer.length)
                    out.write(buffer, 0, Math.min(buffer.length, size - i));
            }
        }
        int received = 0;
        try (InputStream in = conn.getInputStream()) {
            for (int n; (n = in.read(buffer)) != -1; ) received += n;
        }
        long elapsed = System.nanoTime() - start;
        long until = System.currentTimeMillis();
        if ((!upload && received != size) || conn.getResponseCode() != 200)
            throw new IOException("incomplete HTTP transfer");
        System.out.println("RESULT " + from + " " + until + " " + size * 8000.0 / elapsed);
    }
}
