function results = lab2(materials_dir, output_dir, stage)
%LAB2 Document segmentation and same-scanline stereo matching.
% lab2(materials_dir, output_dir) runs all experiments in a new folder.
% Keep ssd_disparity.m beside this file. Requires Image Processing Toolbox.
if nargin < 1 || isempty(materials_dir)
    materials_dir = uigetdir(pwd, 'Select the Lab 2 materials directory');
    if isequal(materials_dir, 0)
        error('lab2:Cancelled', 'No materials directory selected.');
    end
end
if nargin < 2 || isempty(output_dir)
    output_dir = fullfile(pwd, ['lab2-results-', ...
        char(datetime('now', 'Format', 'yyyyMMdd-HHmmss-SSS'))]);
end
if nargin < 3
    stage = 'all';
end
stages = {'otsu', 'niblack', 'sauvola', 'stereo-corridor', 'stereo-triclops'};
if ~ismember(stage, [{'all'}, stages])
    error('lab2:StageNotImplemented', ...
        'Stages: all, otsu, niblack, sauvola, stereo-corridor, stereo-triclops.');
end
if ~isfolder(materials_dir)
    error('lab2:MissingInputs', 'Materials directory does not exist.');
end
if isfolder(output_dir)
    entries = dir(output_dir);
    if any(~ismember({entries.name}, {'.', '..'}))
        error('lab2:OutputExists', 'Use a new or empty output directory.');
    end
else
    mkdir(output_dir);
end
if strcmp(stage, 'all')
    results = struct();
    for index = 1:numel(stages)
        field = strrep(stages{index}, '-', '_');
        results.(field) = lab2(materials_dir, fullfile(output_dir, stages{index}), stages{index});
    end
    plot_document_summary(output_dir);
    write_json(fullfile(output_dir, 'all_results.json'), results);
    return;
elseif strcmp(stage, 'niblack')
    results = run_niblack(materials_dir, output_dir);
    return;
elseif strcmp(stage, 'sauvola')
    results = run_sauvola(materials_dir, output_dir);
    return;
elseif ismember(stage, {'stereo-corridor', 'stereo-triclops'})
    results = run_stereo(materials_dir, output_dir, erase(stage, 'stereo-'));
    return;
end

records = struct([]);
for index = 1:4
    name = sprintf('document%02d', index);
    gray = im2gray(imread(fullfile(materials_dir, [name, '.bmp'])));
    I = im2double(gray);
    GT = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(islogical(GT), 'Ground truth must be binary (logical).');
    assert(isequal(size(I), size(GT)), 'Image and GT must have matching sizes.');

    T = graythresh(I);
    BW = I > T;
    error_pixels = nnz(BW ~= GT);

    difference = BW ~= GT;
    record = struct('image', name, 'rows', size(I, 1), ...
        'columns', size(I, 2), 'threshold_01', T, 'threshold_255', 255*T, ...
        'total_pixels', numel(I), 'error_pixels', error_pixels, ...
        'error_percent', 100*error_pixels/numel(I), ...
        'background_as_text', nnz(~BW & GT), ...
        'text_as_background', nnz(BW & ~GT));
    if index == 1
        records = repmat(record, 4, 1);
    end
    records(index) = record;
    imwrite(gray, fullfile(output_dir, [name, '_gray.png']));
    imwrite(BW, fullfile(output_dir, [name, '_otsu.png']));
    imwrite(difference, fullfile(output_dir, [name, '_difference.png']));
    save(fullfile(output_dir, [name, '_arrays.mat']), ...
        'gray', 'I', 'GT', 'T', 'BW', 'difference', 'record');
    plot_segmentation(I, BW, GT, difference, record, output_dir);
end
results = struct('stage', stage, 'matlab_version', version, ...
    'grayscale_conversion', 'im2double(im2gray(imread(...)))', ...
    'threshold_method', 'graythresh(I), 256 histogram bins', ...
    'binary_convention', '0 = text; 1 = background; BW = I > T', ...
    'metric', 'Number of unequal pixels against GT; no resizing or masking', ...
    'documents', records);
writetable(struct2table(records), fullfile(output_dir, 'otsu_metrics.csv'));
write_json(fullfile(output_dir, 'otsu_results.json'), results);
disp(struct2table(records));
end

function results = run_niblack(materials_dir, output_dir)
windows = [15, 31, 61, 101];
k_values = [-1, -0.8, -0.6, -0.4, -0.2, -0.1, 0];
baseline_window = 31;
baseline_k = -0.2;
all_records = struct([]);
summaries = struct([]);
for index = 1:4
    name = sprintf('document%02d', index);
    gray = im2gray(imread(fullfile(materials_dir, [name, '.bmp'])));
    assert(isa(gray, 'uint8'), 'This stage expects 8-bit document images.');
    I = im2double(gray);
    GT = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(islogical(GT) && isequal(size(I), size(GT)), ...
        'Expected a same-size logical ground truth.');
    records = struct([]);
    best_error = inf;
    for window = windows
        [M, S] = local_statistics(gray, window);
        for k = k_values
            T = M + k .* S;
            BW = I > T;
            error_pixels = nnz(BW ~= GT);
            record = struct('image', name, 'window', window, 'k', k, ...
                'total_pixels', numel(I), 'error_pixels', error_pixels, ...
                'error_percent', 100*error_pixels/numel(I), ...
                'background_as_text', nnz(~BW & GT), ...
                'text_as_background', nnz(BW & ~GT));
            records = [records; record]; %#ok<AGROW>
            if window == baseline_window && k == baseline_k
                baseline = struct('M', M, 'S', S, 'T', T, 'BW', BW, ...
                    'metrics', record);
            end
            if error_pixels < best_error
                best_error = error_pixels;
                best = struct('M', M, 'S', S, 'T', T, 'BW', BW, ...
                    'metrics', record);
            end
        end
    end
    all_records = [all_records; records]; %#ok<AGROW>
    otsu = I > graythresh(I);
    summary = struct('image', name, ...
        'otsu_error_percent', 100*nnz(otsu ~= GT)/numel(I), ...
        'baseline_error_pixels', baseline.metrics.error_pixels, ...
        'baseline_error_percent', baseline.metrics.error_percent, ...
        'best_window', best.metrics.window, 'best_k', best.metrics.k, ...
        'best_error_pixels', best.metrics.error_pixels, ...
        'best_error_percent', best.metrics.error_percent);
    summaries = [summaries; summary]; %#ok<AGROW>
    imwrite(baseline.BW, fullfile(output_dir, [name, '_baseline.png']));
    imwrite(best.BW, fullfile(output_dir, [name, '_best.png']));
    imwrite(best.BW ~= GT, fullfile(output_dir, [name, '_best_difference.png']));
    save(fullfile(output_dir, [name, '_arrays.mat']), ...
        'gray', 'I', 'GT', 'otsu', 'baseline', 'best', 'records');
    plot_local_threshold(I, GT, otsu, 'Otsu', baseline, best, ...
        'Niblack', name, output_dir);
end
results = struct('stage', 'niblack', 'matlab_version', version, ...
    'windows', windows, 'k_values', k_values, ...
    'baseline_window', baseline_window, 'baseline_k', baseline_k, ...
    'standard_deviation', 'Population standard deviation, divisor window^2', ...
    'boundary', 'Replicate edge pixels; include all image pixels in evaluation', ...
    'binary_convention', '0 = text; 1 = background; BW = I > (M + k*S)', ...
    'selection', ['Per-image minimum error on provided GT over this grid; ', ...
        'ties keep the first grid entry. Not held-out test performance.'], ...
    'documents', summaries);
writetable(struct2table(all_records), fullfile(output_dir, 'niblack_grid.csv'));
writetable(struct2table(summaries), fullfile(output_dir, 'niblack_summary.csv'));
write_json(fullfile(output_dir, 'niblack_results.json'), results);
plot_parameter_grid(all_records, windows, k_values, 'Niblack', output_dir);
disp(struct2table(summaries));
end

function results = run_sauvola(materials_dir, output_dir)
% Sauvola and Pietikainen (2000), doi:10.1016/S0031-3203(99)00055-2.
windows = [15, 31, 61, 101];
k_values = [0.1, 0.2, 0.3, 0.4, 0.5];
baseline_window = 31;
baseline_k = 0.2;
R = 0.5;
all_records = struct([]);
summaries = struct([]);
for index = 1:4
    name = sprintf('document%02d', index);
    gray = im2gray(imread(fullfile(materials_dir, [name, '.bmp'])));
    assert(isa(gray, 'uint8'), 'This stage expects 8-bit document images.');
    I = im2double(gray);
    GT = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(islogical(GT) && isequal(size(I), size(GT)), ...
        'Expected a same-size logical ground truth.');
    records = struct([]);
    best_error = inf;
    for window = windows
        [M, S] = local_statistics(gray, window);
        for k = k_values
            T = M .* (1 + k .* (S ./ R - 1));
            BW = I > T;
            error_pixels = nnz(BW ~= GT);
            record = struct('image', name, 'window', window, 'k', k, 'R', R, ...
                'total_pixels', numel(I), 'error_pixels', error_pixels, ...
                'error_percent', 100*error_pixels/numel(I), ...
                'background_as_text', nnz(~BW & GT), ...
                'text_as_background', nnz(BW & ~GT));
            records = [records; record]; %#ok<AGROW>
            if window == baseline_window && k == baseline_k
                baseline = struct('M', M, 'S', S, 'T', T, 'BW', BW, ...
                    'metrics', record);
            end
            if error_pixels < best_error
                best_error = error_pixels;
                best = struct('M', M, 'S', S, 'T', T, 'BW', BW, ...
                    'metrics', record);
            end
        end
    end
    all_records = [all_records; records]; %#ok<AGROW>
    otsu = I > graythresh(I);
    [M, S] = local_statistics(gray, 101);
    niblack = I > (M-S);
    summary = struct('image', name, ...
        'otsu_error_percent', 100*nnz(otsu ~= GT)/numel(I), ...
        'niblack_reference_error_percent', 100*nnz(niblack ~= GT)/numel(I), ...
        'baseline_error_pixels', baseline.metrics.error_pixels, ...
        'baseline_error_percent', baseline.metrics.error_percent, ...
        'best_window', best.metrics.window, 'best_k', best.metrics.k, ...
        'best_error_pixels', best.metrics.error_pixels, ...
        'best_error_percent', best.metrics.error_percent);
    summaries = [summaries; summary]; %#ok<AGROW>
    imwrite(baseline.BW, fullfile(output_dir, [name, '_baseline.png']));
    imwrite(best.BW, fullfile(output_dir, [name, '_best.png']));
    imwrite(best.BW ~= GT, fullfile(output_dir, [name, '_best_difference.png']));
    save(fullfile(output_dir, [name, '_arrays.mat']), ...
        'gray', 'I', 'GT', 'otsu', 'niblack', 'baseline', 'best', 'records');
    plot_local_threshold(I, GT, niblack, 'Niblack 101 x 101, k=-1', ...
        baseline, best, 'Sauvola', name, output_dir);
end
results = struct('stage', 'sauvola', 'matlab_version', version, ...
    'windows', windows, 'k_values', k_values, 'R', R, ...
    'baseline_window', baseline_window, 'baseline_k', baseline_k, ...
    'niblack_reference_window', 101, 'niblack_reference_k', -1, ...
    'formula', 'T = M .* (1 + k .* (S ./ R - 1))', ...
    'reference', 'Sauvola and Pietikainen (2000), doi:10.1016/S0031-3203(99)00055-2', ...
    'standard_deviation', 'Population standard deviation, divisor window^2', ...
    'boundary', 'Replicate edge pixels; include all image pixels in evaluation', ...
    'binary_convention', '0 = text; 1 = background; BW = I > T', ...
    'selection', ['Per-image minimum error on provided GT over this grid; ', ...
        'ties keep the first grid entry. Not held-out test performance.'], ...
    'documents', summaries);
writetable(struct2table(all_records), fullfile(output_dir, 'sauvola_grid.csv'));
writetable(struct2table(summaries), fullfile(output_dir, 'sauvola_summary.csv'));
write_json(fullfile(output_dir, 'sauvola_results.json'), results);
plot_parameter_grid(all_records, windows, k_values, 'Sauvola', output_dir);
disp(struct2table(summaries));
end

function plot_document_summary(output_dir)
for index = 1:4
    name = sprintf('document%02d', index);
    data = load(fullfile(output_dir, 'sauvola', [name, '_arrays.mat']));
    height = round(2*(640*size(data.I, 1)/size(data.I, 2)+60));
    fig = figure('Visible', 'off', 'Color', 'white', 'Position', [40,40,1320,height]);
    cleanup = onCleanup(@() close(fig));
    layout = tiledlayout(fig, 2, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
    nexttile; imshow(data.I, [0,1]); title('Input', 'FontWeight', 'normal');
    nexttile; imshow(data.otsu); title('Otsu', 'FontWeight', 'normal');
    nexttile; imshow(data.niblack); title('Niblack: 101 x 101, k=-1', 'FontWeight', 'normal');
    nexttile; imshow(data.best.BW); title(sprintf('Sauvola: %d x %d, k=%.1f', ...
        data.best.metrics.window, data.best.metrics.window, data.best.metrics.k), 'FontWeight', 'normal');
    title(layout, name, 'Interpreter', 'none');
    exportgraphics(fig, fullfile(output_dir, [name, '_summary.png']), 'Resolution', 150);
    clear cleanup;
end
end

function [M, S] = local_statistics(gray, window)
D = double(gray);
count = window^2;
row = ones(1, window);
col = row';
local_sum = imfilter(imfilter(D, row, 'replicate'), col, 'replicate');
local_squares = imfilter(imfilter(D.^2, row, 'replicate'), col, 'replicate');
% Integer sums avoid cancellation noise in constant 8-bit patches.
M = (local_sum/count)/255;
S = (sqrt(max(count*local_squares - local_sum.^2, 0))/count)/255;
end

function plot_local_threshold(I, GT, reference, reference_name, baseline, best, ...
        method, name, output_dir)
height = max(550, round(3*(640*size(I, 1)/size(I, 2) + 65)));
fig = figure('Visible', 'off', 'Color', 'white', ...
    'Position', [40, 40, 1320, height]);
cleanup = onCleanup(@() close(fig));
layout = tiledlayout(fig, 3, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
nexttile; imshow(I, [0, 1]); title('Input', 'FontWeight', 'normal');
nexttile; imshow(GT); title('Ground truth', 'FontWeight', 'normal');
nexttile; imshow(reference); title(sprintf('%s: %.2f%% error', reference_name, ...
    100*nnz(reference ~= GT)/numel(I)), 'FontWeight', 'normal');
nexttile; imshow(baseline.BW); title(sprintf('%s %d x %d, k=%.1f: %.2f%%', ...
    method, baseline.metrics.window, baseline.metrics.window, baseline.metrics.k, ...
    baseline.metrics.error_percent), 'FontWeight', 'normal');
nexttile; imshow(best.BW); title(sprintf('Grid best: %d x %d, k=%.1f: %.2f%%', ...
    best.metrics.window, best.metrics.window, best.metrics.k, ...
    best.metrics.error_percent), 'FontWeight', 'normal');
nexttile; imshow(best.BW ~= GT); title('Grid-best errors (white)', 'FontWeight', 'normal');
title(layout, name, 'Interpreter', 'none');
exportgraphics(fig, fullfile(output_dir, [name, '_comparison.png']), 'Resolution', 120);
end

function plot_parameter_grid(records, windows, k_values, method, output_dir)
fig = figure('Visible', 'off', 'Color', 'white', ...
    'Position', [40, 40, 1050, 650]);
cleanup = onCleanup(@() close(fig));
layout = tiledlayout(fig, 2, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
for index = 1:4
    name = sprintf('document%02d', index);
    nexttile; hold on;
    for window = windows
        selected = strcmp({records.image}, name) & [records.window] == window;
        plot(k_values, [records(selected).error_percent], '-o', ...
            'LineWidth', 1.3, 'MarkerSize', 4, ...
            'DisplayName', sprintf('%d x %d', window, window));
    end
    xlabel('k'); ylabel('Pixel error (%)');
    title(name, 'Interpreter', 'none', 'FontWeight', 'normal');
    grid on; box off; legend('Location', 'best');
end
title(layout, [method, ' parameter sweep']);
exportgraphics(fig, fullfile(output_dir, 'parameter_sweep.png'), 'Resolution', 140);
end

function plot_segmentation(I, BW, GT, difference, record, output_dir)
height = max(400, round(2 * (640 * size(I, 1)/size(I, 2) + 65)));
fig = figure('Visible', 'off', 'Color', 'white', ...
    'Position', [40, 40, 1320, height]);
cleanup = onCleanup(@() close(fig));
layout = tiledlayout(fig, 2, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
nexttile; imshow(I, [0, 1]); title('Input (grayscale)', 'FontWeight', 'normal');
nexttile; imshow(BW); title(sprintf('Otsu: T = %.4f', record.threshold_01), ...
    'FontWeight', 'normal');
nexttile; imshow(GT); title('Ground truth', 'FontWeight', 'normal');
nexttile; imshow(difference); title(sprintf('Errors (white): %d pixels / %.2f%%', ...
    record.error_pixels, record.error_percent), 'FontWeight', 'normal');
title(layout, record.image, 'Interpreter', 'none');
exportgraphics(fig, fullfile(output_dir, [record.image, '_comparison.png']), ...
    'Resolution', 120);
end

function results = run_stereo(materials_dir, output_dir, pair)
if strcmp(pair, 'corridor')
    files = {'corridorl.jpg', 'corridorr.jpg', 'corridor_disp.jpg'};
else
    files = {'triclopsi2l.jpg', 'triclopsi2r.jpg', 'triclopsid.jpg'};
end
L = im2double(im2gray(imread(fullfile(materials_dir, files{1}))));
R = im2double(im2gray(imread(fullfile(materials_dir, files{2}))));
reference = imread(fullfile(materials_dir, files{3}));
timer = tic;
[D, details] = ssd_disparity(L, R, 11, 11);
elapsed = toc(timer);
valid = details.valid_mask;
histogram = arrayfun(@(d) nnz(D == d), -14:14);
results = struct('stage', ['stereo-', pair], 'matlab_version', version, ...
    'left_file', files{1}, 'right_file', files{2}, 'reference_file', files{3}, ...
    'image_size', size(L), 'window', [11, 11], 'search_range', [-14, 14], ...
    'disparity_definition', 'D(y,x_left) = x_left - x_right', ...
    'border_policy', 'Only full windows in both images; excluded pixels are NaN', ...
    'tie_policy', details.tie_policy, 'runtime_seconds', elapsed, ...
    'pixels_with_full_window', nnz(valid), ...
    'excluded_border_pixels', nnz(~valid), ...
    'min_disparity', min(D(valid)), 'max_disparity', max(D(valid)), ...
    'median_disparity', median(D(valid)), ...
    'pixels_with_multiple_exact_minima', nnz(details.num_minima > 1), ...
    'disparity_values', -14:14, 'disparity_histogram', histogram, ...
    'reference_size', size(reference), ...
    'reference_use', 'Visual reference only; different dimensions, no numerical disparity GT', ...
    'display_note', ['Display D with increasing grayscale to show larger positive disparity brighter. ', ...
        'The handout -D display is saved separately with the same [-15,15] scale.']);
save(fullfile(output_dir, [pair, '_arrays.mat']), 'L', 'R', 'D', 'details', 'reference', 'results');
imwrite(valid, fullfile(output_dir, [pair, '_window_support.png']));
write_json(fullfile(output_dir, [pair, '_results.json']), results);
plot_stereo(L, R, D, reference, output_dir, pair);
disp(results);
end

function plot_stereo(L, R, D, reference, output_dir, pair)
fig = figure('Visible', 'off', 'Color', 'white', 'Position', [40, 40, 1100, 380]);
cleanup = onCleanup(@() close(fig));
layout = tiledlayout(fig, 1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
nexttile; imshow(L); title('Left input', 'FontWeight', 'normal');
nexttile; imshow(R); title('Right input', 'FontWeight', 'normal');
nexttile; show_disparity(D); title('SSD disparity D (pixels)', 'FontWeight', 'normal');
title(layout, [upper(pair(1)), pair(2:end), ': 11 x 11 SSD, d = x(left) - x(right)']);
exportgraphics(fig, fullfile(output_dir, [pair, '_overview.png']), 'Resolution', 150);
clf(fig);
tiledlayout(fig, 1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
nexttile; show_disparity(D); title('D: larger disparity is brighter', 'FontWeight', 'normal', 'FontSize', 11);
nexttile; show_disparity(-D); title('-D: handout display command', 'FontWeight', 'normal', 'FontSize', 11);
nexttile; imshow(reference); title('Supplied reference (not numeric GT)', 'FontWeight', 'normal', 'FontSize', 11);
exportgraphics(fig, fullfile(output_dir, [pair, '_display_check.png']), 'Resolution', 150);
end

function show_disparity(D)
handle = imagesc(D, [-15, 15]);
set(handle, 'AlphaData', isfinite(D));
set(gca, 'Color', [0.85, 0.92, 1]);
axis image off;
colormap(gca, gray(256));
colorbar;
end

function write_json(path, value)
file = fopen(path, 'w');
assert(file ~= -1, 'Cannot open results file for writing.');
cleanup = onCleanup(@() fclose(file));
fprintf(file, '%s\n', jsonencode(value, 'PrettyPrint', true));
end
