import { Component, type ReactNode } from "react";

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    console.error(error);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="grid min-h-screen place-content-center gap-4 p-8 text-center">
        <h1 className="text-4xl">Интерфейс остановился из-за ошибки</h1>
        <p>Обновите страницу и загрузите файл снова. Отметки для проверки сохранены в этом браузере.</p>
        <button type="button" className="btn btn-main justify-self-center" onClick={() => location.reload()}>Обновить страницу</button>
      </main>
    );
  }
}
