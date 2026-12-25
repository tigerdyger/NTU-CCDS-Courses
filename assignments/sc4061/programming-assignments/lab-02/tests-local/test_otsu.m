function test_otsu(materials_dir, output_dir)
%TEST_OTSU Check the outputs with exhaustive threshold search and pixel counts.
results = jsondecode(fileread(fullfile(output_dir, 'otsu_results.json')));
csv = readtable(fullfile(output_dir, 'otsu_metrics.csv'));
assert(numel(results.documents) == 4 && height(csv) == 4);
for index = 1:4
    record = results.documents(index);
    name = record.image;
    data = load(fullfile(output_dir, [name, '_arrays.mat']));
    original = imread(fullfile(materials_dir, [name, '.bmp']));
    expected_gray = rgb2gray(original);
    truth = imread(fullfile(materials_dir, [name, '-GT.tiff']));
    assert(isequal(data.gray, expected_gray) && isequal(data.GT, truth));
    assert(isequal(data.I, double(expected_gray)/255));
    threshold = exhaustive_otsu(expected_gray);
    assert(abs(threshold - data.T) < 1e-12, 'Otsu threshold disagreement.');
    expected_binary = double(expected_gray) > 255*threshold;
    absolute_difference = abs(double(expected_binary) - double(truth));
    error_count = sum(absolute_difference(:));
    assert(isequal(data.BW, expected_binary));
    assert(isequal(data.difference, logical(absolute_difference)));
    assert(error_count == record.error_pixels && error_count == csv.error_pixels(index));
    assert(abs(record.error_percent - 100*error_count/numel(truth)) < 1e-12);
    false_text = sum(expected_binary(truth) == 0);
    missing_text = sum(expected_binary(~truth) == 1);
    assert(false_text == record.background_as_text);
    assert(missing_text == record.text_as_background);
    assert(false_text + missing_text == error_count);
    assert(isequal(imread(fullfile(output_dir, [name, '_gray.png'])), expected_gray));
    assert(isequal(imread(fullfile(output_dir, [name, '_otsu.png'])), expected_binary));
    assert(isequal(imread(fullfile(output_dir, [name, '_difference.png'])), ...
        logical(absolute_difference)));
    fprintf('%s: threshold and %d error pixels independently verified.\n', name, error_count);
end

I = [0, 0.5; 0.6, 1];
T = 0.5;
BW = I > T;
assert(isequal(BW, logical([0, 0; 1, 1])));
GT = ~BW;
assert(nnz(BW ~= GT) == 4 && sum(double(BW(:)) - double(GT(:))) == 0);
assert(graythresh(zeros(5)) == 0 && graythresh(ones(5)) == 0);

try
    lab2(materials_dir, output_dir, 'otsu');
    error('test:NoOverwriteGuard', 'Existing output was not protected.');
catch err
    assert(strcmp(err.identifier, 'lab2:OutputExists'));
end
fprintf('PASS: Otsu outputs, binary convention, metrics, PNGs, and overwrite guard.\n');
end

function T = exhaustive_otsu(gray)
counts = accumarray(double(gray(:)) + 1, 1, [256, 1]);
levels = (0:255)';
scores = -inf(256, 1);
for split = 1:255
    count0 = sum(counts(1:split));
    count1 = sum(counts(split+1:end));
    if count0 == 0 || count1 == 0
        continue;
    end
    mean0 = sum(counts(1:split).*levels(1:split))/count0;
    mean1 = sum(counts(split+1:end).*levels(split+1:end))/count1;
    scores(split) = (count0/numel(gray))*(count1/numel(gray))*(mean0-mean1)^2;
end
best = max(scores);
if ~isfinite(best)
    T = 0;
else
    T = mean(find(scores == best) - 1)/255;
end
end
