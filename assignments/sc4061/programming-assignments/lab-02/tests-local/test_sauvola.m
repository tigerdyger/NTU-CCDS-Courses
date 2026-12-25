function test_sauvola(materials_dir, output_dir, niblack_dir)
%TEST_SAUVOLA Independently check the parameter grid, metrics, and saved images.
results = jsondecode(fileread(fullfile(output_dir, 'sauvola_results.json')));
grid = readtable(fullfile(output_dir, 'sauvola_grid.csv'));
summary = readtable(fullfile(output_dir, 'sauvola_summary.csv'));
assert(results.R == 0.5 && results.baseline_k == 0.2);
assert(height(grid) == 4*numel(results.windows)*numel(results.k_values));
for index = 1:4
    name = sprintf('document%02d', index);
    data = load(fullfile(output_dir, [name, '_arrays.mat']));
    previous = load(fullfile(niblack_dir, [name, '_arrays.mat']));
    gray = rgb2gray(imread(fullfile(materials_dir, [name, '.bmp'])));
    GT = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(isequal(gray, data.gray) && isequal(GT, data.GT));
    assert(isequal(data.I, double(gray)/255));
    assert(isequal(data.otsu, previous.otsu));
    assert(isequal(data.niblack, previous.best.BW));
    rows = grid(strcmp(grid.image, name), :);
    assert(isequal(rows.image, {data.records.image}'));
    for field = {'window', 'k', 'R', 'total_pixels', 'error_pixels', ...
            'background_as_text', 'text_as_background'}
        assert(isequal(rows.(field{1}), [data.records.(field{1})]'));
    end
    for window = results.windows(:)'
        radius = (window-1)/2;
        P = padarray(double(gray), [radius, radius], 'replicate');
        count = window^2;
        sum1 = rectangle_sums(P, window);
        sum2 = rectangle_sums(P.^2, window);
        M = (sum1/count)/255;
        S = (sqrt(max(count*sum2-sum1.^2, 0))/count)/255;
        for k = results.k_values(:)'
            T = M .* (1 + k .* (S ./ results.R - 1));
            BW = data.I > T;
            row = rows(rows.window == window & rows.k == k, :);
            assert(height(row) == 1);
            errors = sum(abs(double(BW(:))-double(GT(:))));
            assert(errors == row.error_pixels);
            assert(nnz(~BW & GT) == row.background_as_text);
            assert(nnz(BW & ~GT) == row.text_as_background);
            assert(abs(100*errors/numel(GT)-row.error_percent) < 1e-10);
            for field = {'baseline', 'best'}
                saved = data.(field{1});
                if saved.metrics.window == window && saved.metrics.k == k
                    assert(isequal(M, saved.M) && isequal(S, saved.S));
                    assert(isequal(T, saved.T) && isequal(BW, saved.BW));
                    % Direct patch mean/std checks the formula without box moments.
                    for point = [1, 1; size(gray); floor(size(gray)/2)]'
                        r = point(1); c = point(2);
                        patch = P(r:r+window-1, c:c+window-1)/255;
                        expected = mean(patch(:)) * ...
                            (1 + k*(std(patch(:), 1)/0.5-1));
                        assert(abs(expected-T(r, c)) < 1e-12);
                    end
                end
            end
        end
    end
    [minimum, best_row] = min(rows.error_pixels);
    assert(minimum == data.best.metrics.error_pixels);
    assert(rows.window(best_row) == data.best.metrics.window);
    assert(rows.k(best_row) == data.best.metrics.k);
    assert(summary.best_error_pixels(index) == minimum);
    assert(summary.baseline_error_pixels(index) == data.baseline.metrics.error_pixels);
    assert(results.documents(index).best_error_pixels == minimum);
    assert(isequal(imread(fullfile(output_dir, [name, '_baseline.png'])), data.baseline.BW));
    assert(isequal(imread(fullfile(output_dir, [name, '_best.png'])), data.best.BW));
    assert(isequal(imread(fullfile(output_dir, [name, '_best_difference.png'])), ...
        data.best.BW ~= GT));
    fprintf('%s: %d Sauvola parameter combinations and Niblack reference verified.\n', ...
        name, height(rows));
end
try
    lab2(materials_dir, output_dir, 'sauvola');
    error('test:NoOverwriteGuard', 'Existing output was not protected.');
catch err
    assert(strcmp(err.identifier, 'lab2:OutputExists'));
end
fprintf('PASS: Sauvola formula, parameters, errors, reference, PNGs, and overwrite guard.\n');
end

function sums = rectangle_sums(P, window)
C = zeros(size(P)+1);
C(2:end, 2:end) = cumsum(cumsum(P, 1), 2);
sums = C(window+1:end, window+1:end) - C(1:end-window, window+1:end) ...
    - C(window+1:end, 1:end-window) + C(1:end-window, 1:end-window);
end
