import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "@fontsource/ibm-plex-mono/400.css";
import "./styles/tokens.css";
import "./styles/app.css";
import "./styles/landing.css";
import { LazyMotion, MotionConfig } from "motion/react";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import { SessionProvider } from "./hooks/useSession.jsx";
import { ThemeProvider, useTheme } from "./hooks/useTheme.jsx";
import { ToastProvider } from "./hooks/useToast.jsx";

const features = () => import("./components/motion.js").then((loaded) => loaded.default);

function Motion({ children }) {
  return <MotionConfig reducedMotion={useTheme().motion ? "never" : "always"}>{children}</MotionConfig>;
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <ThemeProvider>
        <LazyMotion features={features} strict>
          <Motion>
            <SessionProvider>
              <ToastProvider>
                <App />
              </ToastProvider>
            </SessionProvider>
          </Motion>
        </LazyMotion>
      </ThemeProvider>
    </BrowserRouter>
  </StrictMode>,
);
