function test_niblack(materials_dir, output_dir)
%TEST_NIBLACK Verify local moments by integral images and direct patch statistics.
results = jsondecode(fileread(fullfile(output_dir, 'niblack_results.json')));
grid = readtable(fullfile(output_dir, 'niblack_grid.csv'));
summary = readtable(fullfile(output_dir, 'niblack_summary.csv'));
assert(height(grid) == 4*numel(results.windows)*numel(results.k_values));
for index = 1:4
    name = sprintf('document%02d', index);
    data = load(fullfile(output_dir, [name, '_arrays.mat']));
    gray = rgb2gray(imread(fullfile(materials_dir, [name, '.bmp'])));
    GT = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(isequal(gray, data.gray) && isequal(GT, data.GT));
    assert(isequal(data.I, double(gray)/255));
    rows = grid(strcmp(grid.image, name), :);
    assert(isequal(rows.image, {data.records.image}'));
    for field = {'window', 'k', 'total_pixels', 'error_pixels', ...
            'background_as_text', 'text_as_background'}
        assert(isequal(rows.(field{1}), [data.records.(field{1})]'));
    end
    assert(max(abs(rows.error_percent-[data.records.error_percent]')) < 1e-10);
    for window = results.windows(:)'
        [M, S] = integral_statistics(gray, window);
        radius = (window-1)/2;
        padded = padarray(double(gray)/255, [radius, radius], 'replicate');
        positions = [1, 1; size(gray); floor(size(gray)/2); 1, size(gray, 2)];
        for point = positions'
            r = point(1); c = point(2);
            patch = padded(r:r+window-1, c:c+window-1);
            assert(abs(M(r, c)-mean(patch(:))) < 1e-12);
            assert(abs(S(r, c)-std(patch(:), 1)) < 1e-12);
        end
        for k = results.k_values(:)'
            T = M + k*S;
            BW = data.I > T;
            row = rows(rows.window == window & rows.k == k, :);
            assert(height(row) == 1);
            count = sum(abs(double(BW(:))-double(GT(:))));
            assert(count == row.error_pixels);
            assert(nnz(~BW & GT) == row.background_as_text);
            assert(nnz(BW & ~GT) == row.text_as_background);
            assert(abs(100*count/numel(GT) - row.error_percent) < 1e-10);
            for field = {'baseline', 'best'}
                saved = data.(field{1});
                if saved.metrics.window == window && saved.metrics.k == k
                    assert(isequal(M, saved.M) && isequal(S, saved.S));
                    assert(isequal(T, saved.T) && isequal(BW, saved.BW));
                end
            end
        end
    end
    [minimum, best_row] = min(rows.error_pixels);
    assert(minimum == data.best.metrics.error_pixels);
    assert(rows.window(best_row) == data.best.metrics.window);
    assert(rows.k(best_row) == data.best.metrics.k);
    assert(summary.best_error_pixels(index) == minimum);
    assert(results.documents(index).best_error_pixels == minimum);
    assert(isequal(imread(fullfile(output_dir, [name, '_baseline.png'])), data.baseline.BW));
    assert(isequal(imread(fullfile(output_dir, [name, '_best.png'])), data.best.BW));
    assert(isequal(imread(fullfile(output_dir, [name, '_best_difference.png'])), ...
        data.best.BW ~= GT));
    assert(isequal(data.otsu, data.I > graythresh(data.I)));
    fprintf('%s: all %d parameter combinations independently verified.\n', name, height(rows));
end
for value = [0, 128, 255]
    gray = repmat(uint8(value), 7, 9);
    [M, S] = integral_statistics(gray, 31);
    assert(all(S(:) == 0) && all(M(:) == double(value)/255));
    assert(~any(im2double(gray) > M-0.2*S, 'all'));
end
fprintf('PASS: population statistics, borders, masks, grid selection, errors, and files.\n');
end

function [M, S] = integral_statistics(gray, window)
radius = (window-1)/2;
P = padarray(double(gray), [radius, radius], 'replicate');
sum1 = rectangle_sums(P, window);
sum2 = rectangle_sums(P.^2, window);
count = window^2;
M = (sum1/count)/255;
S = (sqrt(max(count*sum2-sum1.^2, 0))/count)/255;
end

function sums = rectangle_sums(P, window)
C = zeros(size(P)+1);
C(2:end, 2:end) = cumsum(cumsum(P, 1), 2);
sums = C(window+1:end, window+1:end) - C(1:end-window, window+1:end) ...
    - C(window+1:end, 1:end-window) + C(1:end-window, 1:end-window);
end
