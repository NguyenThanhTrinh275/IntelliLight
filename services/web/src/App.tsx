// Two screens of the web (architecture: Phạm vi ba tầng): Thế hệ and Live (D-046).
import { useState } from "react";

import { credentials, login, logout } from "./api";
import { GenerationsPage } from "./GenerationsPage";
import { LivePage } from "./LivePage";

type Screen = "generations" | "live";

export function App() {
  const [screen, setScreen] = useState<Screen>("live");
  const [signedIn, setSignedIn] = useState(credentials() !== null);
  const [password, setPassword] = useState("");

  return (
    <div className="app">
      <header>
        <strong>IntelliLight</strong>
        <nav>
          <button className={screen === "live" ? "active" : ""} onClick={() => setScreen("live")}>
            Live
          </button>
          <button
            className={screen === "generations" ? "active" : ""}
            onClick={() => setScreen("generations")}
          >
            Thế hệ
          </button>
        </nav>
        <div className="login">
          {signedIn ? (
            <button
              onClick={() => {
                logout();
                setSignedIn(false);
              }}
            >
              Đăng xuất
            </button>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                login("admin", password);
                setPassword("");
                setSignedIn(true);
              }}
            >
              <input
                type="password"
                placeholder="Mật khẩu người trực"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="submit">Đăng nhập</button>
            </form>
          )}
        </div>
      </header>
      <main>{screen === "live" ? <LivePage /> : <GenerationsPage />}</main>
    </div>
  );
}
