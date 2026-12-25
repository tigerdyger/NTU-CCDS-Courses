function test_ssd_disparity(output_dir, pair)
%TEST_SSD_DISPARITY Compare vectorized matching with direct patch SSD.
rng(4061, 'twister');
L = rand(41, 81);
for shift = [-14, -7, 0, 6, 14]
    R = rand(size(L));
    overlap = max(1, 1+shift):min(size(L, 2), size(L, 2)+shift);
    R(:, overlap-shift) = L(:, overlap);
    [D, details] = ssd_disparity(L, R, 11, 11);
    cols = max(6, 6+shift):min(76, 76+shift);
    assert(all(D(6:36, cols) == shift, 'all'));
    assert(all(details.best_ssd(6:36, cols) == 0, 'all'));
    assert(all(isnan(D(1:5, :)), 'all') && all(isnan(D(end-4:end, :)), 'all'));
    fprintf('Synthetic shift %+d recovered on every fully corresponding window.\n', shift);
end
L = rand(13, 23);
R = rand(size(L));
for window = [1, 1; 3, 5; 7, 3; 13, 23]'
    [D, details] = ssd_disparity(L, R, window(1), window(2));
    [expected, costs] = brute_force(L, R, window(1), window(2));
    assert(isequaln(D, expected));
    mask = isfinite(expected);
    assert(max(abs(details.best_ssd(mask)-costs(mask))) < 1e-10);
    fprintf('%d x %d windows: all pixels agree with direct patch SSD.\n', window);
end
[D, details] = ssd_disparity(ones(21, 51), ones(21, 51), 11, 11);
assert(all(D(details.valid_mask) == 0));
assert(details.num_minima(11, 26) == 29);
assert(nnz(details.valid_mask) == 11*41);
L = uint8(randi([0,255], 17, 19));
R = uint8(randi([0,255], 17, 19));
assert(isequaln(ssd_disparity(L, R, 3, 3), ...
    ssd_disparity(im2double(L), im2double(R), 3, 3)));
must_fail(@() ssd_disparity(zeros(5), zeros(6), 3, 3), 'ssd:ImageSize');
must_fail(@() ssd_disparity(zeros(5), zeros(5), 2, 3), 'ssd:WindowSize');
must_fail(@() ssd_disparity(zeros(5), zeros(5), 7, 3), 'ssd:WindowSize');
must_fail(@() ssd_disparity(2*ones(5), zeros(5), 3, 3), 'ssd:ImageRange');
fprintf('PASS: shift signs, range limits, borders, ties, shapes, datatypes, and validation.\n');
if nargin > 0
    if nargin < 2
        pair = 'corridor';
    end
    check_stereo_output(output_dir, pair);
end
end

function check_stereo_output(output_dir, pair)
a = load(fullfile(output_dir, [pair, '_arrays.mat']));
assert(isequal(size(a.D), size(a.L), size(a.R)));
mask = false(size(a.D));
mask(6:end-5, 6:end-5) = true;
assert(isequal(isfinite(a.D), mask));
assert(isequal(a.details.valid_mask, mask));
assert(isequal(logical(imread(fullfile(output_dir, [pair, '_window_support.png']))), mask));
assert(all(abs(a.D(mask)) < 15) && all(a.D(mask) == fix(a.D(mask))));
[height, width] = size(a.D);
[ys, xs] = ndgrid(unique([6:25:height-5, height-5]), unique([6:25:width-5, width-5]));
points = [ys(:), xs(:)];
if strcmp(pair, 'corridor')
    points = [points; 221,146; 131,131];
end
metadata = jsondecode(fileread(fullfile(output_dir, [pair, '_results.json'])));
assert(strcmp(metadata.stage, ['stereo-', pair]));
assert(metadata.pixels_with_full_window == nnz(mask));
assert(metadata.excluded_border_pixels == nnz(~mask));
assert(metadata.pixels_with_multiple_exact_minima == nnz(a.details.num_minima > 1));
assert(metadata.median_disparity == median(a.D(mask)));
counts = arrayfun(@(d) nnz(a.D == d), -14:14);
assert(isequal(metadata.disparity_histogram(:), counts(:)));
assert(sum(counts) == nnz(mask));
for i = 1:size(points, 1)
    y = points(i, 1);
    xl = points(i, 2);
    patchL = a.L(y-5:y+5, xl-5:xl+5);
    costs = inf(1, 29);
    for d = -14:14
        xr = xl-d;
        if xr < 6 || xr > size(a.R, 2)-5
            continue;
        end
        patchR = a.R(y-5:y+5, xr-5:xr+5);
        costs(d+15) = sum((patchL - patchR).^2, 'all');
    end
    selected_cost = costs(a.D(y, xl)+15);
    assert(abs(selected_cost-min(costs)) < 1e-12);
    assert(abs(selected_cost-a.details.best_ssd(y, xl)) < 1e-12);
end
fprintf('PASS: saved %s metadata, support, and %d direct SSD spot checks.\n', pair, size(points, 1));
if strcmp(pair, 'corridor')
    fprintf('Corridor disparities: near sphere (221,146) = %g; far wall (131,131) = %g.\n', ...
        a.D(221,146), a.D(131,131));
end
end

function [D, costs] = brute_force(L, R, height, width)
ry = (height-1)/2;
rx = (width-1)/2;
D = nan(size(L));
costs = nan(size(L));
for y = ry+1:size(L, 1)-ry
    for xl = rx+1:size(L, 2)-rx
        patchL = L(y-ry:y+ry, xl-rx:xl+rx);
        best = inf;
        for d = [0, reshape([1:14; -(1:14)], 1, [])]
            xr = xl-d;
            if xr-rx < 1 || xr+rx > size(R, 2)
                continue;
            end
            patchR = R(y-ry:y+ry, xr-rx:xr+rx);
            ssd = sum((patchL - patchR).^2, 'all');
            if ssd < best
                best = ssd;
                D(y, xl) = d;
            end
        end
        costs(y, xl) = best;
    end
end
end

function must_fail(operation, identifier)
try
    operation();
    error('test:MissingError', 'Invalid input was accepted.');
catch err
    assert(strcmp(err.identifier, identifier));
end
end
