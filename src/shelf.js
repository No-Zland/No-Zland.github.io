/* 书架交互：搜索 / 分类 / 收藏 / 排序 / 书架与封面切换 / 书目详情。
   数据由 build_blog.py 以 JSON 写在页面里；所有状态只存在本机 localStorage。 */
(function () {
  var FAV_KEY = 'shelf:favorites';
  var VIEW_KEY = 'shelf:view';

  function readArray(key) {
    try {
      var value = JSON.parse(localStorage.getItem(key) || '[]');
      return Array.isArray(value) ? value : [];
    } catch (e) {
      return [];
    }
  }

  function saveArray(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) {}
  }

  function normalize(text) {
    return String(text || '').toLowerCase().replace(/\s+/g, ' ').trim();
  }

  function init() {
    var root = document.querySelector('[data-shelf]');
    if (!root || root.getAttribute('data-shelf-ready') === '1') return;
    root.setAttribute('data-shelf-ready', '1');

    var dataNode = root.querySelector('.shelf-data');
    var payload = { books: [], notesHref: '', notesCount: 0 };
    if (dataNode) {
      try { payload = JSON.parse(dataNode.textContent || '{}'); } catch (e) {}
    }
    var books = payload.books || [];
    var byId = {};
    books.forEach(function (book) {
      book.search = normalize([book.title, book.author, book.category]
        .concat(book.tags || []).join(' '));
      byId[book.id] = book;
    });

    var buttons = Array.prototype.slice.call(root.querySelectorAll('.shelf-book'));
    var rows = Array.prototype.slice.call(root.querySelectorAll('[data-shelf-row]'));
    var search = root.querySelector('[data-shelf-search]');
    var clearBtn = root.querySelector('[data-shelf-clear]');
    var sort = root.querySelector('[data-shelf-sort]');
    var chips = Array.prototype.slice.call(root.querySelectorAll('[data-shelf-filter]'));
    var viewButtons = Array.prototype.slice.call(root.querySelectorAll('[data-shelf-view]'));
    var visibleEl = root.querySelector('[data-shelf-visible]');
    var labelEl = root.querySelector('[data-shelf-query-label]');
    var favCountEl = root.querySelector('[data-shelf-fav-count]');
    var emptyEl = root.querySelector('[data-shelf-empty]');
    var dialog = root.querySelector('[data-shelf-dialog]');
    var dCover = root.querySelector('[data-shelf-d-cover]');
    var dTitle = root.querySelector('[data-shelf-d-title]');
    var dAuthor = root.querySelector('[data-shelf-d-author]');
    var dCat = root.querySelector('[data-shelf-d-cat]');
    var dDesc = root.querySelector('[data-shelf-d-desc]');
    var dTags = root.querySelector('[data-shelf-d-tags]');
    var dPages = root.querySelector('[data-shelf-d-pages]');
    var dSize = root.querySelector('[data-shelf-d-size]');
    var dAdded = root.querySelector('[data-shelf-d-added]');
    var dRel = root.querySelector('[data-shelf-d-rel]');
    var dStatus = root.querySelector('[data-shelf-d-status]');
    var dPdf = root.querySelector('[data-shelf-d-pdf]');
    var dNotes = root.querySelector('[data-shelf-notes]');
    var dHint = root.querySelector('[data-shelf-d-hint]');
    var favBtn = root.querySelector('[data-shelf-fav]');
    var copyBtn = root.querySelector('[data-shelf-copy]');
    var prevBtn = root.querySelector('[data-shelf-prev]');
    var nextBtn = root.querySelector('[data-shelf-next]');
    var positionEl = root.querySelector('[data-shelf-position]');

    if (!buttons.length) return;

    var state = {
      filter: 'all',
      query: '',
      sort: 'category',
      view: 'shelf',
      favorites: readArray(FAV_KEY),
      currentId: null
    };

    try {
      var savedView = localStorage.getItem(VIEW_KEY);
      if (savedView === 'shelf' || savedView === 'grid') state.view = savedView;
      else if (window.matchMedia && window.matchMedia('(max-width: 640px)').matches) state.view = 'grid';
    } catch (e) {}

    function isFavorite(id) {
      return state.favorites.indexOf(id) !== -1;
    }

    function syncFavoriteUi() {
      buttons.forEach(function (button) {
        var fav = isFavorite(button.getAttribute('data-book'));
        button.setAttribute('data-fav', fav ? '1' : '0');
        button.classList.toggle('is-fav', fav);
      });
      if (favCountEl) favCountEl.textContent = String(state.favorites.length);
      if (favBtn && state.currentId) {
        var favNow = isFavorite(state.currentId);
        favBtn.textContent = favNow ? '★ 已收藏' : '☆ 收藏';
        favBtn.classList.toggle('is-fav', favNow);
        favBtn.setAttribute('aria-pressed', favNow ? 'true' : 'false');
      }
    }

    function toggleFavorite(id) {
      var index = state.favorites.indexOf(id);
      if (index === -1) state.favorites.push(id);
      else state.favorites.splice(index, 1);
      saveArray(FAV_KEY, state.favorites);
      syncFavoriteUi();
      if (state.filter === 'fav') applyFilters();
    }

    function applyView(view) {
      state.view = view === 'grid' ? 'grid' : 'shelf';
      root.setAttribute('data-view', state.view);
      viewButtons.forEach(function (button) {
        var active = button.getAttribute('data-shelf-view') === state.view;
        button.classList.toggle('is-active', active);
        button.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      try { localStorage.setItem(VIEW_KEY, state.view); } catch (e) {}
    }

    function filterLabel() {
      var parts = [];
      if (state.filter === 'fav') parts.push('收藏');
      else if (state.filter !== 'all') parts.push(state.filter);
      if (state.query) parts.push('搜索「' + state.query + '」');
      return parts.length ? parts.join(' · ') : '全部分类';
    }

    function matches(book) {
      if (state.filter === 'fav' && !isFavorite(book.id)) return false;
      if (state.filter !== 'all' && state.filter !== 'fav' && book.category !== state.filter) return false;
      if (state.query) {
        var tokens = state.query.split(' ').filter(Boolean);
        for (var i = 0; i < tokens.length; i += 1) {
          if (book.search.indexOf(tokens[i]) === -1) return false;
        }
      }
      return true;
    }

    function sortedVisible() {
      var visible = buttons.filter(function (button) {
        return !button.classList.contains('is-hidden');
      });
      if (state.sort === 'category') return visible;
      return visible.slice().sort(function (a, b) {
        return (Number(a.style.order) || 0) - (Number(b.style.order) || 0);
      });
    }

    function applyOrder() {
      var order = null;
      if (state.sort === 'title') {
        order = buttons.slice().sort(function (a, b) {
          var ba = byId[a.getAttribute('data-book')] || {};
          var bb = byId[b.getAttribute('data-book')] || {};
          return String(ba.title || '').localeCompare(String(bb.title || ''), 'zh-Hans-CN');
        });
      } else if (state.sort === 'size') {
        order = buttons.slice().sort(function (a, b) {
          return Number(b.getAttribute('data-size')) - Number(a.getAttribute('data-size'));
        });
      } else if (state.sort === 'added') {
        order = buttons.slice().sort(function (a, b) {
          return Number(b.getAttribute('data-added')) - Number(a.getAttribute('data-added'));
        });
      }
      buttons.forEach(function (button) { button.style.order = ''; });
      if (order) {
        order.forEach(function (button, index) { button.style.order = String(index); });
      }
    }

    function applyFilters() {
      var visibleIds = {};
      var count = 0;
      buttons.forEach(function (button) {
        var book = byId[button.getAttribute('data-book')];
        var show = book ? matches(book) : true;
        button.classList.toggle('is-hidden', !show);
        if (show) {
          count += 1;
          visibleIds[button.getAttribute('data-book')] = true;
        }
      });
      rows.forEach(function (row) {
        var has = Array.prototype.some.call(row.querySelectorAll('.shelf-book'), function (button) {
          return !button.classList.contains('is-hidden');
        });
        row.classList.toggle('is-hidden', !has);
      });
      applyOrder();
      if (visibleEl) visibleEl.textContent = String(count);
      if (labelEl) labelEl.textContent = filterLabel();
      if (emptyEl) emptyEl.hidden = count !== 0;
      chips.forEach(function (chip) {
        var value = chip.getAttribute('data-shelf-filter');
        var active = value === state.filter;
        chip.classList.toggle('is-active', active);
        chip.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      syncFavoriteUi();
      updateNav();
    }

    function setFilter(value) {
      state.filter = value || 'all';
      applyFilters();
    }

    function updateNav() {
      if (!state.currentId) return;
      var list = sortedVisible();
      var index = -1;
      for (var i = 0; i < list.length; i += 1) {
        if (list[i].getAttribute('data-book') === state.currentId) { index = i; break; }
      }
      if (positionEl) positionEl.textContent = index >= 0 ? (index + 1) + ' / ' + list.length : '';
      if (prevBtn) prevBtn.disabled = index <= 0;
      if (nextBtn) nextBtn.disabled = index < 0 || index >= list.length - 1;
    }

    function fillDialog(book, button) {
      if (dCover) {
        dCover.innerHTML = '';
        var coverNode = button.querySelector('.book-card-cover');
        if (coverNode) {
          var clone = coverNode.cloneNode(true);
          clone.removeAttribute('style');
          dCover.appendChild(clone);
        }
      }
      if (dTitle) dTitle.textContent = book.title || '未命名';
      if (dAuthor) dAuthor.textContent = book.author || '未署名';
      if (dCat) dCat.textContent = book.category || '未分类';
      if (dDesc) dDesc.textContent = book.desc || '这本书还没有写简介。';
      if (dStatus) dStatus.textContent = book.status || '在架';
      if (dPages) dPages.textContent = book.pages ? book.pages + ' 页' : '—';
      if (dSize) dSize.textContent = book.sizeLabel || '—';
      if (dAdded) dAdded.textContent = book.addedLabel || '—';
      if (dRel) {
        dRel.textContent = book.rel || '';
        dRel.title = book.rel || '';
      }
      if (dTags) {
        dTags.innerHTML = '';
        (book.tags || []).forEach(function (tag) {
          var span = document.createElement('span');
          span.className = 'book-tag';
          span.textContent = tag;
          dTags.appendChild(span);
        });
      }
      if (dPdf) {
        if (book.online && book.pdfUrl) {
          dPdf.hidden = false;
          dPdf.href = book.pdfUrl;
        } else {
          dPdf.hidden = true;
          dPdf.removeAttribute('href');
        }
      }
      if (dNotes) {
        if (payload.notesHref) {
          dNotes.hidden = false;
          dNotes.href = payload.notesHref;
        } else {
          dNotes.hidden = true;
          dNotes.removeAttribute('href');
        }
      }
      if (dHint) {
        if (book.online) {
          dHint.textContent = 'PDF 已随站点发布，点击「打开 PDF」会在新标签页阅读。';
        } else if (book.available) {
          dHint.textContent = 'PDF 只保存在本地内容目录，没有上传到站点；可复制路径后在电脑上打开。';
        } else {
          dHint.textContent = '书目和封面已随仓库提交；这本 PDF 只在本机，当前站点不含原文件。';
        }
        dHint.dataset.default = dHint.textContent;
      }
      if (favBtn) {
        var fav = isFavorite(book.id);
        favBtn.textContent = fav ? '★ 已收藏' : '☆ 收藏';
        favBtn.classList.toggle('is-fav', fav);
        favBtn.setAttribute('aria-pressed', fav ? 'true' : 'false');
      }
      state.currentId = book.id;
      updateNav();
    }

    function openBook(id) {
      var button = buttons.filter(function (item) {
        return item.getAttribute('data-book') === id;
      })[0];
      var book = byId[id];
      if (!button || !book || !dialog) return;
      fillDialog(book, button);
      if (!dialog.open) {
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
      }
      try { history.replaceState(null, '', '#book-' + id); } catch (e) { location.hash = 'book-' + id; }
    }

    function closeBook() {
      if (!dialog || !dialog.open) return;
      if (typeof dialog.close === 'function') dialog.close();
      else dialog.removeAttribute('open');
    }

    function step(delta) {
      if (!state.currentId) return;
      var list = sortedVisible();
      var index = -1;
      for (var i = 0; i < list.length; i += 1) {
        if (list[i].getAttribute('data-book') === state.currentId) { index = i; break; }
      }
      var next = list[index + delta];
      if (next) openBook(next.getAttribute('data-book'));
    }

    function copyPath(book) {
      var text = book.path || book.rel || '';
      if (!text) return;
      var done = function () {
        if (!dHint) return;
        dHint.textContent = '已复制路径：' + text;
        window.setTimeout(function () {
          dHint.textContent = dHint.dataset.default || 'PDF 只保存在本地内容目录，没有上传到站点；可复制路径后在电脑上打开。';
        }, 2400);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, done);
        return;
      }
      var input = document.createElement('textarea');
      input.value = text;
      input.setAttribute('readonly', '');
      input.style.position = 'fixed';
      input.style.opacity = '0';
      document.body.appendChild(input);
      input.select();
      try { document.execCommand('copy'); } catch (e) {}
      document.body.removeChild(input);
      done();
    }

    root.addEventListener('click', function (event) {
      var target = event.target;
      if (!target || !target.closest) return;
      var bookBtn = target.closest('.shelf-book');
      if (bookBtn) {
        openBook(bookBtn.getAttribute('data-book'));
        return;
      }
      var filterBtn = target.closest('[data-shelf-filter]');
      if (filterBtn) {
        setFilter(filterBtn.getAttribute('data-shelf-filter'));
        return;
      }
      var viewBtn = target.closest('[data-shelf-view]');
      if (viewBtn) {
        applyView(viewBtn.getAttribute('data-shelf-view'));
        return;
      }
      if (target.closest('[data-shelf-clear]')) {
        if (search) { search.value = ''; search.focus(); }
        state.query = '';
        if (clearBtn) clearBtn.hidden = true;
        applyFilters();
        return;
      }
      if (target.closest('[data-shelf-reset]')) {
        if (search) search.value = '';
        state.query = '';
        state.filter = 'all';
        if (clearBtn) clearBtn.hidden = true;
        applyFilters();
        return;
      }
      if (target.closest('[data-shelf-fav]') && state.currentId) {
        toggleFavorite(state.currentId);
        return;
      }
      if (target.closest('[data-shelf-copy]') && state.currentId) {
        copyPath(byId[state.currentId] || {});
        return;
      }
      if (target.closest('[data-shelf-prev]')) { step(-1); return; }
      if (target.closest('[data-shelf-next]')) { step(1); return; }
    });

    if (search) {
      search.addEventListener('input', function () {
        state.query = normalize(search.value);
        if (clearBtn) clearBtn.hidden = !search.value;
        applyFilters();
      });
    }
    if (sort) {
      sort.addEventListener('change', function () {
        state.sort = sort.value;
        applyFilters();
      });
    }

    if (dialog) {
      dialog.addEventListener('click', function (event) {
        if (event.target === dialog) closeBook();
      });
      dialog.addEventListener('close', function () {
        state.currentId = null;
        if (location.hash.indexOf('#book-') === 0) {
          try { history.replaceState(null, '', location.pathname + location.search); } catch (e) {}
        }
      });
      dialog.addEventListener('keydown', function (event) {
        if (event.key === 'ArrowLeft') { event.preventDefault(); step(-1); }
        else if (event.key === 'ArrowRight') { event.preventDefault(); step(1); }
      });
      if (dNotes) {
        dNotes.addEventListener('click', function () { closeBook(); });
      }
    }

    function openFromHash() {
      if (location.hash.indexOf('#book-') !== 0) return;
      var id = location.hash.slice(6);
      try { id = decodeURIComponent(id); } catch (e) {}
      if (byId[id]) openBook(id);
    }

    applyView(state.view);
    applyFilters();
    window.addEventListener('hashchange', openFromHash);
    openFromHash();

    root.__blogShelf = { openBook: openBook, closeBook: closeBook, applyFilters: applyFilters };
  }

  window.BlogShelf = { init: init };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
