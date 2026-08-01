import { Downloader } from "./components/downloader";

const platforms = ["YouTube", "Instagram", "TikTok", "VK", "Rutube", "Twitch", "X / Twitter"];

const faq = [
  {
    question: "Какие ссылки поддерживаются?",
    answer:
      "Публичные видео, клипы, reels и посты с популярных площадок. Доступность конкретного формата зависит от источника.",
  },
  {
    question: "Можно скачать только звук?",
    answer:
      "Да. Если источник отдаёт аудиодорожку, KEO Saver предложит MP3 или M4A вместе с вариантами видео.",
  },
  {
    question: "Вы храните мои файлы?",
    answer:
      "Нет. Временный файл удаляется после передачи, а ссылка на скачивание работает один раз и быстро истекает.",
  },
  {
    question: "Почему приватное видео не скачивается?",
    answer:
      "Сервис работает с публично доступным контентом. Закрытые публикации, возрастные ограничения и защита площадки могут помешать обработке.",
  },
];

const jsonLd = {
  "@context": "https://schema.org",
  "@type": "WebApplication",
  name: "KEO Saver",
  applicationCategory: "MultimediaApplication",
  operatingSystem: "Any",
  inLanguage: "ru-RU",
  description: "Онлайн-сервис для скачивания публичных видео и аудио по ссылке.",
  offers: { "@type": "Offer", price: "0", priceCurrency: "RUB" },
};

export default function Home() {
  return (
    <main>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }}
      />

      <header className="site-header shell">
        <a className="brand" href="#top" aria-label="KEO Saver — на главную">
          <span className="brand-mark" aria-hidden="true">K</span>
          <span>KEO Saver</span>
        </a>
        <nav aria-label="Основная навигация">
          <a href="#how">Как работает</a>
          <a href="#faq">Вопросы</a>
        </nav>
        <a className="header-action" href="#download">Скачать видео</a>
      </header>

      <section className="hero shell" id="top">
        <div className="hero-copy">
          <p className="eyebrow"><span /> Ссылка превращается в файл</p>
          <h1>Скачивай видео.<br /><em>Оставляй момент.</em></h1>
          <p className="hero-lead">
            Вставь ссылку, выбери качество и получи готовое видео или аудио — без регистрации и лишних шагов.
          </p>
          <div className="hero-proof" aria-label="Преимущества">
            <span>Без регистрации</span>
            <span>Выбор качества</span>
            <span>Файл удаляется после выдачи</span>
          </div>
        </div>

        <div className="hero-tool" id="download">
          <div className="tool-orbit orbit-one" aria-hidden="true" />
          <div className="tool-orbit orbit-two" aria-hidden="true" />
          <Downloader />
        </div>
      </section>

      <section className="platform-strip" aria-label="Поддерживаемые площадки">
        <div className="platform-track">
          {[...platforms, ...platforms].map((platform, index) => (
            <span key={`${platform}-${index}`}><i aria-hidden="true" />{platform}</span>
          ))}
        </div>
      </section>

      <section className="section shell" id="how">
        <div className="section-heading">
          <p className="kicker">Три простых шага</p>
          <h2>От ссылки до файла<br />за пару минут</h2>
          <p>Знакомый сценарий Telegram-бота — теперь прямо в браузере.</p>
        </div>
        <div className="steps-grid">
          <article className="step-card step-coral">
            <span className="step-number">01</span>
            <div className="step-icon" aria-hidden="true">↗</div>
            <h3>Вставь ссылку</h3>
            <p>Скопируй адрес публичного ролика, reels, клипа или поста.</p>
          </article>
          <article className="step-card step-mint">
            <span className="step-number">02</span>
            <div className="step-icon" aria-hidden="true">≋</div>
            <h3>Выбери формат</h3>
            <p>Сервис покажет доступное качество видео и варианты аудио.</p>
          </article>
          <article className="step-card step-blue">
            <span className="step-number">03</span>
            <div className="step-icon" aria-hidden="true">↓</div>
            <h3>Скачай файл</h3>
            <p>Одноразовая ссылка отдаст файл и истечёт после использования.</p>
          </article>
        </div>
      </section>

      <section className="feature-section">
        <div className="shell feature-grid">
          <div className="feature-visual" aria-hidden="true">
            <div className="format-stack">
              <div className="format-pill format-yellow"><b>1080P</b><span>BEST</span></div>
              <div className="format-pill format-coral"><b>720P</b><span>MP4</span></div>
              <div className="format-pill format-mint"><b>320</b><span>MP3</span></div>
              <div className="format-pill format-blue"><b>M4A</b><span>AUDIO</span></div>
            </div>
          </div>
          <div className="feature-copy">
            <p className="kicker">Контроль качества</p>
            <h2>Не просто «скачать».<br />Скачать как нужно.</h2>
            <p>
              KEO Saver анализирует доступные дорожки и предлагает реальные варианты, которые отдаёт источник: от компактного аудио до лучшего видео.
            </p>
            <ul>
              <li><span>01</span> Видео в доступном разрешении</li>
              <li><span>02</span> MP3 и M4A, когда есть аудио</li>
              <li><span>03</span> Оценка размера до загрузки</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="trust-section shell">
        <div className="trust-card">
          <p className="kicker">Приватность по умолчанию</p>
          <h2>Файл пришёл.<br />Следов не осталось.</h2>
          <p>Мы не создаём медиатеку и не публикуем историю ссылок. Временные файлы удаляются после передачи.</p>
          <div className="trust-metrics">
            <div><strong>1×</strong><span>одноразовая ссылка</span></div>
            <div><strong>15 мин</strong><span>жизнь сессии</span></div>
            <div><strong>0</strong><span>обязательных аккаунтов</span></div>
          </div>
        </div>
        <aside className="legal-note">
          <span className="legal-symbol" aria-hidden="true">!</span>
          <div>
            <h3>Уважай авторские права</h3>
            <p>Скачивай только собственный контент, материалы с разрешением автора или файлы, использование которых допускается законом и правилами площадки.</p>
          </div>
        </aside>
      </section>

      <section className="faq-section shell" id="faq">
        <div className="section-heading faq-heading">
          <p className="kicker">Коротко о важном</p>
          <h2>Частые вопросы</h2>
        </div>
        <div className="faq-list">
          {faq.map((item, index) => (
            <details key={item.question} open={index === 0}>
              <summary><span>{String(index + 1).padStart(2, "0")}</span>{item.question}<i aria-hidden="true">+</i></summary>
              <p>{item.answer}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="final-cta">
        <div className="shell final-cta-inner">
          <p>Ссылка уже скопирована?</p>
          <h2>Тогда сохрани момент.</h2>
          <a href="#download">Перейти к скачиванию <span aria-hidden="true">↗</span></a>
        </div>
      </section>

      <footer className="site-footer shell">
        <a className="brand footer-brand" href="#top"><span className="brand-mark" aria-hidden="true">K</span><span>KEO Saver</span></a>
        <p>Инструмент для личного и разрешённого использования публичных материалов.</p>
        <span>© {new Date().getFullYear()} KEO Saver</span>
      </footer>
    </main>
  );
}
