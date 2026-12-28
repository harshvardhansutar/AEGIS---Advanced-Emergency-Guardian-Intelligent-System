import { BrowserRouter, Routes, Route } from "react-router-dom";

import Sidebar from "../components/Sidebar";
import Header from "../components/Header";

import LiveDetection from "../pages/LiveDetection";
import VideoAnalysis from "../pages/VideoAnalysis";
import Incidents from "../pages/Incidents";
import Settings from "../pages/Settings";
import Analytics from "../pages/Analytics";
import "./App.css";

function App() {
    return (
        <BrowserRouter>
            <div className="app">
                <Sidebar />

                <div className="main">
                    <Header />

                    <main className="content">
                        <Routes>
                            <Route
                                path="/"
                                element={<LiveDetection />}
                            />

                            <Route
                                path="/video-analysis"
                                element={<VideoAnalysis />}
                            />

                            <Route
                                path="/incidents"
                                element={<Incidents />}
                            />

                            <Route
                                path="/settings"
                                element={<Settings />}
                            />

                            <Route
                                path="/analytics"
                                element={<Analytics />}
                            />
                        </Routes>
                    </main>
                </div>
            </div>
        </BrowserRouter>
    );
}

export default App;
